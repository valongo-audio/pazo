# Legal Notice and Attribution

Pazo
Copyright (C) 2026 Valongo Audio

This product includes software developed by Valongo Audio (https://valongoaudio.com/).

## License

### Source code, skills, rules, skin, and documentation — `AGPL-3.0-or-later`

Unless otherwise noted below, all source code (`src/`), agent skills (`skills/`),
agent rules (`rules/`), Surge XT skin assets (`src/pazo/skins/Pazo.surge-skin/`
excluding the bundled Inter font), documentation (`docs/`, `README.md`), tests,
and examples in this repository are free software licensed under the **GNU Affero
General Public License, version 3 or (at your option) any later version**
(`AGPL-3.0-or-later`). See [LICENSE](LICENSE) for the full text.

Under `AGPL-3.0-or-later`, anyone who redistributes modified versions or offers a
modified version of Pazo as a network or cloud service must make the complete
corresponding source code available under the same license.

### Public JSON Schemas — `MIT`

Where public format schema files (`docs/*.schema.json`) are published in this
repository, they are licensed under the **MIT License**
([MIT](https://opensource.org/licenses/MIT)) so any DAW, MCP server, or tool can
read and write Valongo Audio formats freely.

### Your music and generated assets — 100% yours

Music, MIDI files, `.tradosong` arrangements, `.style` files, `.casalsong` files,
note maps, synth presets, and DAW projects that **you** create with Pazo are
**100% yours and royalty-free from Valongo Audio, including for commercial use**,
and are not subject to the copyleft obligations of `AGPL-3.0-or-later`.

## Bundled third-party components

- **Inter font** (`src/pazo/skins/Pazo.surge-skin/fonts/Inter-*.ttf`): licensed
  under the SIL Open Font License 1.1 (`OFL-1.1`). The full license text is
  included in
  [src/pazo/skins/Pazo.surge-skin/fonts/OFL.txt](src/pazo/skins/Pazo.surge-skin/fonts/OFL.txt).

## Optional third-party integrations (not bundled)

Pazo has no internal runtime dependency on third-party DAW MCP servers and does
not bundle them. Users who optionally pair Pazo with an external DAW MCP server
rely on independent open-source projects governed by their own licenses:

- **TwelveTake Studios REAPER MCP** (`twelvetake-reaper-mcp`): Copyright
  TwelveTake Studios LLC, licensed under the MIT License
  (https://github.com/TwelveTake-Studios/reaper-mcp). Optional setup helper
  available via `pazo setup --reaper-mcp`.
- **AbletonMCP** (`ableton-mcp`): Copyright Siddharth Ahuja (`ahujasid`),
  licensed under the MIT License (https://github.com/ahujasid/ableton-mcp).
  Optional setup helper available via `pazo setup --ableton-mcp`.
- **WigAI**: Copyright fabb, licensed under the MIT License
  (https://github.com/fabb/WigAI). Optional setup helper available via
  `pazo setup --bitwig-mcp`.

## Trademarks

Valongo Audio, Pazo, Trado, Casal, and Reza are names and marks of Valongo Audio.
Consistent with Section 7(e) of `AGPL-3.0-or-later`, the license does not grant
permission to use the trade names, trademarks, service marks, logos, or product
names of Valongo Audio except as required for reasonable and customary factual
attribution and reproducing required notices. Modified distributions and forks
must use a distinct name and branding; see [TRADEMARK.md](TRADEMARK.md).

Third-party product names (such as Bitwig Studio, REAPER, MorningDAW, Cubase,
Studio Pro, Logic Pro, Ableton Live, LUNA, Vital, and Surge XT) are trademarks of
their respective owners and are used strictly to identify compatibility.

## Contributions

External contributions are accepted under the Valongo Audio Contributor License
Agreement (CLA); see [CONTRIBUTING.md](CONTRIBUTING.md).
