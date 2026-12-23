"""
Parallel support-function solves for pyoNearOpt.batch_oracle.

Each worker process builds its own copy of the model, adds the same region constraints
as the main explorer (positive emission limit, Q >= q, cost cap) and a NearOptimalExplorer
with its own gurobi_persistent instance. A batch of k directions is then solved in k
processes at once. The scaling (lo, hi) of the main explorer is sent with every task, so
all processes return points in the same scaled space.

The model is built by a function given by its import path ("module:function", called
with builder_kwargs in the worker; it must return a constructed ModelApi), so that the
workers do not depend on how the main script reads the data.
"""

import importlib
import logging
import multiprocessing
import time

import numpy as np

log = logging.getLogger(__name__)

_EXPLORER = None  # NearOptimalExplorer of the worker process


def _init_worker(builder, builder_kwargs, setup):
    global _EXPLORER
    logging.basicConfig(level=logging.WARNING)
    from adopt_net0.wrappers import NearOptimalExplorer

    from .caps import cost_cap_from_dict
    from .costs import model_of
    from .model_setup import set_emission_constraints
    from .variables import EXPLORATION_TERMS

    module, function = builder.split(":")
    m_api = getattr(importlib.import_module(module), function)(**builder_kwargs)
    hub = m_api.model
    set_emission_constraints(model_of(hub), setup["pos_limit"], setup["q"])
    cap = cost_cap_from_dict(setup["cap"])
    variables = {name: EXPLORATION_TERMS[name] for name in setup["names"]}
    _EXPLORER = NearOptimalExplorer(
        hub,
        variables,
        epsilon=cap.epsilon,
        cost_optimum=setup["cost_optimum"],
        cost_limit=cap,
        solver_options=setup.get("solver_options"),
    )


def _support(task):
    direction, lo, hi = task
    if _EXPLORER.lo is None or not (
        np.array_equal(_EXPLORER.lo, lo) and np.array_equal(_EXPLORER.hi, hi)
    ):
        _EXPLORER.set_bounds(lo, hi)
    start = time.time()
    z, value = _EXPLORER.support_function(direction)
    return z, value, _EXPLORER.records[-1], time.time() - start


class SupportPool:
    """
    Pool of worker processes for batch_oracle: batch_support_function(directions) solves the
    directions in parallel and records the points in the main explorer

    :param explorer: main NearOptimalExplorer (scaling, records)
    :param int workers: number of processes (one model copy each)
    :param str builder: "module:function" that returns a constructed ModelApi
    :param dict builder_kwargs: keyword arguments of the builder
    :param dict setup: pos_limit, q, cap (to_dict), names, cost_optimum, solver_options
    """

    def __init__(self, workers, builder, builder_kwargs, setup):
        self.workers = workers
        self.explorer = None
        self.solve_times = []  # per solve, s
        self.batch_times = []  # wall-clock per batch, s
        self.pool = multiprocessing.get_context("spawn").Pool(
            workers, initializer=_init_worker, initargs=(builder, builder_kwargs, setup)
        )

    def attach(self, explorer):
        self.explorer = explorer

    def batch_support_function(self, directions):
        explorer = self.explorer
        lo, hi = explorer.lo, explorer.hi
        tasks = [(np.asarray(d, dtype=float), lo, hi) for d in directions]
        start = time.time()
        results = self.pool.map(_support, tasks, chunksize=1)
        self.batch_times.append(time.time() - start)
        points, values = [], []
        for z, value, y, solve_time in results:
            points.append(z)
            values.append(value)
            explorer.record(y)
            self.solve_times.append(solve_time)
        values = explorer.floor_support_values(
            np.array([t[0] for t in tasks]), np.array(points), values
        )
        log_msg = (
            f"Batch of {len(tasks)} support solves in {self.batch_times[-1]:.1f} s "
            f"(sum of solve times {sum(r[3] for r in results):.1f} s)"
        )
        print(log_msg)
        log.info(log_msg)
        return np.array(points), values

    def close(self):
        self.pool.close()
        self.pool.join()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.pool.terminate() if exc[0] is not None else self.close()
        return False
