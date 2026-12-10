# GFL2 Logger

A `mitmproxy`-based packet logger and GUI utility for *Girls' Frontline 2: Exilium* that captures game data packets and exports structured CSV files for tracking and downstream optimization tools.

## Flower Stat Extraction (Packet `11163`)

When enabled in the GUI (**Flowers** option), the logger captures `11163` packets, decodes 7-digit stat codes (`[Slot][Bucket][StatID][Pips]`), assigns tier labels (`T2`–`T4`) based on total pip sum, and writes a timestamped CSV (`gfl2logger_flowers_<UTC>.csv`).

Once export finishes, the log window reports a concise summary line with the output filename, total flowers parsed, and per-tier counts (`T2`, `T3`, `T4`).

### CSV Columns

| Column | Description |
| :--- | :--- |
| `f1`, `instance_id`, `f4` | Packet metadata and item instance identifier |
| `tier` | Overall tier rating (`T2`, `T3`, or `T4`) derived from total pips |
| `num_stat_lines` | Number of stat lines on the flower (`2` or `3`) |
| `pip_sum` | Combined pip/level sum across the flower's stats |
| `primary_class`, `primary_stat`, `primary_pips`, `primary_code` | Primary stat class, stat name, pip count, and raw 7-digit code |
| `secondary_stat`, `secondary_stat_class`, `secondary_stat_level` | First extra stat name, class, and numeric pip level |
| `tertiary_stat`, `tertiary_stat_class`, `tertiary_stat_level` | Second extra stat name, class, and numeric pip level (blank when `num_stat_lines` is `2`) |
| `secondary_codes` | Extra stat codes formatted as a bracketed list string (e.g., `[2400201, 2201001]`) |
| `raw_tuple` | Full decoded stat tuple formatted as a bracketed list string (e.g., `[1300203, 2400201, 2201001]`) |

## How to Use

1. **Start the logger first:** Launch `gfl2logger.exe` (or run `main.py` from your Python environment) before opening the game.
2. **Enable Flower logging:** Confirm the **Flowers** checkbox is checked in the GUI, and click **Save config** if you want your option selection persisted.
3. **Log in to the game:** Enter the game client so login/inventory packets are captured through the proxy.
4. **Check the log output:** Watch the log window for the summary line showing the generated `gfl2logger_flowers_<timestamp>.csv` file, total parsed flower count, and `T2` / `T3` / `T4` breakdown.
4a. **Verify that the "total parsed flower count matches what you have in your storeroom, the log files sometimes duplicate flowers**
5. **The `gfl2logger_flowers_<timestamp>.csv` file will be generated in the same directory where you ran this tool from. Check to make sure it exists.**
6. **Import for optimization:** Open or import the generated `gfl2logger_flowers_<timestamp>.csv` file into your spreadsheet or optimization tool.



# gfl2logger

## Installation

### For Regular Users
Executable binaries can be downloaded from [Releases](https://github.com/blead/gfl2logger/releases).

### Build from Source
The instruction below uses [PDM](https://pdm-project.org/en/latest/#installation) to manage dependencies and run scripts.

```sh
git clone https://github.com/blead/gfl2logger
cd gfl2logger
pdm install
pdm run pyinstaller
```

Without PDM, check dependencies and scripts in `pyproject.toml` and install/run them manually.

## How It Works

It reads data transmitted by the client in real-time and logs any data of interest to local files. It does not attempt to initiate or change any connections.

## Support

### Platforms and Regions

This is made for Windows PC client and has been confirmed to work in both DW and HP regions. It is very possible to support other regions but the author currently does not have a good way to test.

There are currently no plans to support other platforms, but emulator is technically close enough to PC that it might be a possibility in the future.

### Data

Support for other data can be added in the future especially if there are valid use cases for them. Mapping between different data is likely the next milestone for future releases.

| Name | Description | Occurrences | Log Format |
| --- | --- | --- | --- |
| `Weapons` | Weapons owned. | login | CSV |
| `Attachments` | Attachments owned. | login | CSV |
| `CommonKeys` | Common Keys owned. | login | CSV |
| `GuildMembers` | Platoon members and their contributions/scores. | login (twice?), reconnection , Platoon pages | CSV |
| `Formations` | Saved Formations. This currently needs to be mapped with weapons, attachments, and common keys to give complete information. | login, reconnection | JSON |

Any opinions and suggestions regarding usage, data, and format will be very welcome.
