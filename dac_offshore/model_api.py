from pathlib import Path
import json

import adopt_net0 as adopt
from dac_offshore.create_input_data import InputDataCreator
from dac_offshore.global_vars import CO2_PRICE, THREADS


class ModelApi:

    def __init__(self, test, run_root=None, climate_year= None, scenario=None, baseline_root=None,
                 nodes=None, electricity_import=None):
        """
        :param run_root: run folder Run_<n> (dac_offshore.runs), results in
            run_root/<climate year>/<scenario>
        :param baseline_root: run folder of the baseline (baseline emissions), default: run_root
        """

        # top-level settings
        self.test = test
        self.model_year = 2040
        self.climate_year = climate_year
        self.scenario = scenario
        self.run_root = None if run_root is None else Path(run_root)
        baseline_root = self.run_root if baseline_root is None else Path(baseline_root)

        # in the run folders, one file per climate year, so that parallel runs of different climate years do not interfere
        if baseline_root is not None:
            self.baseline_emissions_path = baseline_root / f"baseline_emissions_cy{self.climate_year}.json"

        if test:
            self.start_period = 50
            self.end_period = 51
        else:
            self.start_period = None
            self.end_period = None

        # test settings, applied when the input data is read (input data stays untouched)
        # only these nodes and the networks between them (None: all nodes)
        self.nodes = nodes
        # electricity imports at all nodes, e.g. {"Import limit": MW, "Import price": EUR/MWh,
        # "Import emission factor": t/MWh} (None: as in the input data)
        self.electricity_import = electricity_import

        # input folder data path
        self.input_data_path = Path(__file__).resolve().parent / 'input_data' / (str(self.model_year) + "_" + str(self.climate_year) + "_" + str(self.scenario))

        # model settings
        self.threads = THREADS  # gurobi threads, None: as in ConfigModel.json

        # model
        self.model = None


    def build_model(self):

        self.model = adopt.ModelHub()
        self.read_data()

    def read_data(self):
        """Reads the input data into self.model (created before), with the test settings"""
        data = self.model.data
        if self.nodes is not None:
            read_topology = data._read_topology
            read_network_data = data._read_network_data

            def read_topology_test():
                read_topology()
                missing = set(self.nodes) - set(data.topology["nodes"])
                if missing:
                    raise ValueError(f"Nodes {missing} are not in {self.input_data_path}")
                data.topology["nodes"] = list(self.nodes)

            def read_network_data_test():
                read_network_data()
                for period, networks in data.network_data.items():
                    data.network_data[period] = {
                        name: network for name, network in networks.items()
                        if self._restrict_network(network)
                    }

            data._read_topology = read_topology_test
            data._read_network_data = read_network_data_test

        if self.electricity_import is not None:
            read_time_series = data._read_time_series

            def read_time_series_test():
                read_time_series()
                time_series = data.time_series["full"]
                for period in data.topology["investment_periods"]:
                    for node in data.topology["nodes"]:
                        for key, value in self.electricity_import.items():
                            column = (period, node, "CarrierData", "electricity", key)
                            if column not in time_series.columns:
                                raise KeyError(f"{column} is not in the input data")
                            time_series[column] = value

            data._read_time_series = read_time_series_test

        self.model.read_data(self.input_data_path, start_period=self.start_period, end_period=self.end_period)
        InputDataCreator.define_charging_efficiencies(self.model)

    def _restrict_network(self, network):
        """
        Keeps the arcs between self.nodes (the other network data is looked up per arc)

        :return: False if no arc is left
        """
        network.connection = network.connection.loc[self.nodes, self.nodes]
        network.distance = network.distance.loc[self.nodes, self.nodes]
        return bool((network.connection == 1).any().any())

    def define_save_paths(self):
        # one folder (incl. Summary.xlsx) per climate year and scenario, so that parallel runs interfere less
        run_save_path = self.run_root / str(self.climate_year) / str(self.scenario)
        summary_save_path = run_save_path

        Path(run_save_path).mkdir(parents=True, exist_ok=True)

        self.model.data.model_config["reporting"]["save_summary_path"]["value"] = summary_save_path
        self.model.data.model_config["reporting"]["save_path"]["value"] = run_save_path

    def construct_model(self):
        # before the solver is defined (_define_solver_settings)
        if self.threads is not None:
            self.model.data.model_config["solveroptions"]["threads"]["value"] = self.threads
        self.model.construct_model()
        self.model.construct_balances()
        self.model._define_solver_settings()

    def solve_model(self, optimization_type, neg_target_Mt=None):

        if optimization_type == "cost":

            self.model.data.model_config["reporting"]["case_name"]["value"] = \
                f"{self.scenario}_baseline_cy{self.climate_year}_co2_tax{CO2_PRICE}"
            # same storage and flow penalties as the emission-target runs, so that costs are comparable
            self.model._optimize_cost_penalized()

            # save baseline emissions
            model = self.model.model[self.model.info_solving_algorithms["aggregation_model"]]
            baseline_emissions = sum(model.periods[p].var_emissions_pos.value for p in model.set_periods)
            
            # Save baseline emissions to file
            data = {}
            if self.baseline_emissions_path.exists():
                with open(self.baseline_emissions_path, 'r') as f:
                    data = json.load(f)
            data[str(self.climate_year)] = baseline_emissions

            with open(self.baseline_emissions_path, 'w') as f:
                json.dump(data, f)

        elif optimization_type == "cost_at_emission_reduction":
            with open(self.baseline_emissions_path, 'r') as f:
                data = json.load(f)
            baseline_emissions_pos = data[str(self.climate_year)]

            pos_limit = baseline_emissions_pos

            neg_target_t = neg_target_Mt*10**6
            self.model.data.model_config["reporting"]["case_name"]["value"] = \
                f"{self.scenario}_neg_E_{int(neg_target_Mt)}Mt_cy{self.climate_year}_co2_tax{CO2_PRICE}"
            self.model._optimize_north_sea_dac(pos_limit=pos_limit, neg_target=neg_target_t)
