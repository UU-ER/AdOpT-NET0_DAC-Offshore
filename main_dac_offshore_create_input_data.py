"""
Input data of all scenarios and climate years from the clean data
(dac_offshore.create_input_data): technology and network data, CO2 pipeline costs and
CO2 pressures, written to dac_offshore/input_data.
"""

from dac_offshore.create_input_data import InputDataCreator


def main():
    InputDataCreator().create_input_data()


if __name__ == "__main__":
    main()
