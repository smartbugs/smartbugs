**@tool authors** Think about integrating your tool yourself, with optimal settings, rather than waiting for a third party to do so. Issue a pull request, contact us for support!

**@users** Bare in mind that alongside maintained tools like Mythril, Oyente+, Semgrep, Slither and Solhint, SmartBugs also offers unmaintained academic research prototypes, which may be incompatible with current Solidity and EVM versions.

# SmartBugs: A Framework for Analysing Ethereum Smart Contracts

<a href="https://github.com/smartbugs/smartbugs/releases"><img alt="Smartbugs release" src="https://img.shields.io/github/release/smartbugs/smartbugs.svg"></a>
<a href="https://github.com/smartbugs/smartbugs/blob/master/LICENSE"><img alt="Smartbugs license" src="https://img.shields.io/github/license/smartbugs/smartbugs.svg?color=blue"></a>
<span class="badge-crypto"><a href="#support-and-donate" title="Donate to this project using Cryptocurrency"><img src="https://img.shields.io/badge/crypto-donate-red.svg" alt="crypto donate button" /></a></span>
<a href="#Supported-Tools"><img alt="analysis tools" src="https://img.shields.io/badge/analysis tools-29-blue"></a>


SmartBugs is an extensible platform with a uniform interface to tools
that analyse blockchain programs for weaknesses and other properties,
described in the <a href="https://arxiv.org/pdf/2306.05057.pdf">paper</a>
```
Monika di Angelo, Thomas Durieux, João F. Ferreira, Gernot Salzer:
"SmartBugs 2.0: An Execution Framework for Weakness Detection in Ethereum Smart Contracts",
in Proc. 38th IEEE/ACM International Conference on Automated Software Engineering (ASE),
pages 2102-2105, IEEE Computer Society, 2023.
```


## Features

- *29 supported tools, 3 modes* for analysing Solidity source
  code, deployment bytecode, and runtime code.

- *Modular integration of analysers.* All it takes to add
  a new tool is a Docker image encapsulating the tool and a few lines
  in a config file. To make the output accessible in a standardised
  format, add a small Python script.
  
- *Parallel, randomised, restartable execution* of the tasks for the
  optimal use of resources when performing a bulk analysis. If
  execution is interrupted, it can be resumed by running SmartBugs
  with the same parameters again.

- *Standardised output format.* Scripts parse and normalise the output
  of the tools to allow for an automated analysis of the results across
  tools.

- *Automatic download of an appropriate Solidity compiler* matching
  the contract under analysis, and injection into the Docker image.

- *Output of results in SARIF format,* for integration into Github
  workflows.

- *Platform independence:* SmartBugs has been tested with Linux, MacOS
  and Windows.

## Supported Tools

|      | version | Solidity | bytecode | runtime code |
| :--- | :--- | :---: | :---: | :--: |
| [Aderyn](https://github.com/Cyfrin/aderyn) | 0.6.8 | :heavy_check_mark: |                    |                    |
| [CCC (CPG Contract Checker)](https://github.com/Fraunhofer-AISEC/cpg-contract-checker) |IMC-24 (#c531ae3) | :heavy_check_mark: |                    |                    |
| [ConFuzzius](https://github.com/christoftorres/ConFuzzius) | 0.0.1 (#4315fb7) | :heavy_check_mark: |                    |                    |
| [Conkas](https://github.com/smartbugs/conkas)        | #4e0f256 | :heavy_check_mark: |                    | :heavy_check_mark: |
| [Ethainter](https://zenodo.org/record/3760403)               |  |                    |                    | :heavy_check_mark: |
| [eThor](https://secpriv.wien/ethor)  | 2023 <sup>[2]</sup> |                    |                    | :heavy_check_mark: |
| [EVMLiSA](https://github.com/lisa-analyzer/evm-lisa) <sup>[5]</sup> | #44ae6dd | :heavy_check_mark: |                    | :heavy_check_mark: |
| [GPTScan](https://github.com/GPTScan/GPTScan) <sup>[4]</sup> | #29a1747 | :heavy_check_mark: |                    |                    |
| [HoneyBadger](https://github.com/christoftorres/HoneyBadger) | #ff30c9a | :heavy_check_mark: |                    | :heavy_check_mark: |
| [LLMSmartAudit](https://github.com/LLMAudit/LLMSmartAuditTool) <sup>[4]</sup> | #c507fe4 | :heavy_check_mark: |                    |                    |
| [MadMax](https://github.com/nevillegrech/MadMax) | #6e9a6e9     |                    |                    | :heavy_check_mark: |
| [Maian](https://github.com/smartbugs/MAIAN)          | #4bab09a | :heavy_check_mark: | :heavy_check_mark: | :heavy_check_mark: |
| [Mando](https://github.com/stephan-klein/ge-sc-machine) | 0.1 | :heavy_check_mark: |                    |                    |
| [Mando HGT](https://github.com/stephan-klein/ge-sc-machine/tree/hgt) | v0.1-hgt | :heavy_check_mark: |                    |                    |
| [Manticore](https://github.com/trailofbits/manticore) <sup>[3]</sup>   | 0.3.7 | :heavy_check_mark: |                    |                    |
| [Mythril](https://github.com/ConsenSys/mythril) | 0.24.8+ (#125914a)  <sup>[2]</sup> | :heavy_check_mark: | :heavy_check_mark: | :heavy_check_mark: |
| [Osiris](https://github.com/christoftorres/Osiris)        | #d1ecc37 | :heavy_check_mark: |                    | :heavy_check_mark: |
| [Oyente+](https://github.com/smartbugs/oyente_plus) <sup>[1]</sup> | #060ca34 | :heavy_check_mark: |                    | :heavy_check_mark: |
| [Pakala](https://github.com/palkeo/pakala)   | 1.1.10 (#c84ef38) |                    |                    | :heavy_check_mark: |
| [Securify](https://github.com/eth-sri/securify)              |  | :heavy_check_mark: |                    | :heavy_check_mark: |
| [Securify2](https://github.com/eth-sri/securify2)              |  | :heavy_check_mark: |                    | |
| [Semgrep](https://github.com/Decurity/semgrep-smart-contracts)/[Decurity](https://github.com/Decurity/semgrep-smart-contracts)  | 1.131.0/1.2.1 <sup>[2]</sup> | :heavy_check_mark: |                    |                    |
| [sFuzz](https://github.com/duytai/sFuzz) | 2019-03-01 (#48934c0) | :heavy_check_mark: |  |  |
| [Slither](https://github.com/crytic/slither)  | 0.11.6 <sup>[2]</sup> | :heavy_check_mark: |                    |                    |
| [Smartcheck](https://github.com/smartdec/smartcheck)         |  | :heavy_check_mark: |                    |                    |
| [Solhint](https://github.com/protofire/solhint) | 6.0.0 <sup>[2]</sup> | :heavy_check_mark: |                    |                    |
| [teEther](https://github.com/nescio007/teether)      | #04adf56 |                    |                    | :heavy_check_mark: |
| [Vandal](https://github.com/usyd-blockchain/vandal)  | #d2b0043 |                    |                    | :heavy_check_mark: |
| [VulHunter](https://github.com/stephan-klein/VulHunter) | 0.1 | :heavy_check_mark: | :heavy_check_mark: |                    |

**Notes:**

**[1]** `oyente+` is an update of the now unmaintained [Oyente](https://github.com/smartbugs/oyente) tool, available in SmartBugs as `oyente`. Oyente is limited to outdated EVM versions
(corresponding roughly to Solidity 0.4.x), as it doesn't handle EVM
operations introduced after its release. Oyente+ extends Oyente by such
operations, without adding detectors for further weaknesses.
Oyente+ is maintained and handles recent EVM versions.

**[2]** Older versions available, see the [tools](tools/) folder.

**[3]** This tool may not be adequately configured and therefore may not produce useful results. Feel free to submit a fix.

**[4]** LLM-based tools. They call an external API (DeepSeek by default, as the considerably cheaper option; OpenAI or any OpenAI-compatible endpoint via `GPTSCAN_PROVIDER` / `LLM_PROVIDER`) and need an API key at run time, LLMSmartAudit also a model id, passed as environment variables that SmartBugs forwards into the container (see the `env:` entry and the comments in their `config.yaml`). Every analysed contract costs API calls, which is why they are not part of `-t all`; select them explicitly with `-t gptscan` or `-t llmsmartaudit`.

**[5]** Available as two tools: `evmlisa` uses the settings stated in the EVMLiSA paper (`--stack-size 40 --stack-set-size 10`); `evmlisa-conservative` links unresolved jumps to all jump destinations (`--link-unsound-jumps-to-all-jumpdest`, as in the authors' benchmark scripts). Neither configuration is guaranteed to be sound. The image `smartbugs/evmlisa:44ae6dd` is not published yet; build it first with `docker build --platform linux/amd64 -t smartbugs/evmlisa:44ae6dd tools/evmlisa/docker`. EVMLiSA analyses runtime code only (`.sol` and `.rt.hex`; plain `.hex` files get no task), and `evmlisa-conservative` can take up to about 30 minutes per contract, so run it with `--timeout`.

## Installation

SmartBugs has been tested with Linux, MacOS and Windows. It depends on
Docker and Python.  For details, see the [installation
instructions](doc/installation.md).

## Usage

SmartBugs provides a uniform command-line interface to all tools.  Two
utilities allow the user to reparse analysis results at any time after
the analysis and to extract the data into a form suitable for a
database.

As an example, the following commands analyse the contracts in the `samples` folder with all available tools and write the parsed output to `results.csv`.

```console
./smartbugs -t all -f samples/* --timeout 600
./reparse results
./results2csv -p results > results.csv
```

For details, see the [usage notes](doc/usage.md) and the [SmartBugs wiki](https://github.com/smartbugs/smartbugs/wiki).

## Smart Contract Datasets

See our [information on available datasets](doc/datasets.md) if you
are looking for input data. The number of contracts
in these datasets ranges from 10 to 250,000.

## Academia: How to Cite

If you use SmartBugs or one of the datasets above, you may want to cite
your sources. See the [list of publications](doc/academia.md) for details.

## Support and Donate
You can show your appreciation for the project and support future development by donating.

**🙌 ETH Donations:** `0xA4FBA2908162646197aca90b84B095BE4D16Ae53` 🙌

## License

The [license](LICENSE) applies to all files in the repository,
with the exception of the smart contracts in the `samples` folder.
The files there were obtained from [Etherscan](http://etherscan.io)
and retain their original licenses.
