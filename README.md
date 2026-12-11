# Smart Order Routing Kit for Forwarders

This kit reproduces the worked example from a working paper on freight quoting. It applies a customer-value tolerance to eligible rates and selects the option with the lowest total cost inside that band. It records the decision so a reader can reconstruct the choice from the sample data and policy.

## Quick start

From the kit directory, run the commands below in order. Python 3 with its standard library is sufficient.

```sh
python3 sor_beispiel.py
python3 pruefe_kit.py
python3 pruefe_schema.py
```

The first command writes ausgabe/execution_record.json. The routing tests cover eligibility, missing charges, price matching, reconciliation and reproducibility. The schema checks cover historical rate reconstruction, duplicate messages, repeat booking attempts and the integrity of quotes and execution records. The core-system interface is simulated. The kit uses fictional data, and its filenames and console output are in German.

## Citation

Gandolfi, P. (2026). Smart order routing for forwarders: Finding and proving the best available price in seconds (Gandolfi Insight Working Paper No. 2026/23, Version 1.0). Zenodo. https://doi.org/10.5281/zenodo.25084283

## License

Apache 2.0 for code. CC BY 4.0 for text and figures. See LICENSE and the release license notice.
