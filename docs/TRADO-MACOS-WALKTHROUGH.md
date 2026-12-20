# Trado and Pazo on macOS

Use this walkthrough to write a two-part drum song for a kit you already play, hear it in your DAW, and change a step through Pazo Link. Trado handles MIDI sequencing. Your drum instrument supplies the sound. Use the VST3 or AU MIDI FX in a compatible macOS DAW.

## Run with your kit in a DAW

### 1. Install Pazo with the Trado profile

Install Pazo with `uv tool` and run `pazo setup --profile trado`:

```sh
uv tool install --python 3.12 "pazo[mcp] @ https://github.com/valongo-audio/pazo/releases/download/v1.0.0-beta.13/pazo-1.0.0b13-py3-none-any.whl"
pazo setup --profile trado
```

From a local checkout, use the installer script instead (preview first with `--dry-run` if you want to inspect changes before writing):

```sh
./install.sh --profile trado --dry-run
./install.sh --profile trado
```

Setup registers the local MCP server and links the Trado skill for your detected clients. Pass `--clients <list>` to target specific clients, or `--uninstall` to remove those Trado registrations. Restart or reconnect your MCP client after setup.

**Manual fallback:** if you prefer to edit your client's existing stdio registration by hand instead of running setup, keep its command and arguments, append `--profile trado` after `pazo-mcp` (or `pazo.mcp_server` for a wheel install), and reconnect. For a checkout-backed registration, the command ends as follows (use your actual path):

```text
uv run --no-project --python 3.12 --with 'mcp>=1.0.0' --with-editable /absolute/path/to/pazo pazo-mcp --profile trado
```

Ask the client to call `doctor` and check that it discovers `create_trado_note_map`, `generate_trado_song` and `read_live_session`. Check the reported `pazo-link` path for live editing and note any schema warning. The profile's plugin diagnostic lists **Trado VST3**. Check availability of **Trado MIDI** separately in the DAW when using the AU.

In Terminal, `uv tool install` puts `pazo` on your `PATH`. If you installed from a checkout and have no `pazo` on your shell path, define this shell function with your checkout path:

```sh
pazo() { uv run --no-project --python 3.12 --with-editable '/absolute/path/to/pazo' pazo "$@"; }
```

```sh
pazo --version
pazo --profile trado doctor
work="${PAZO_WORKSPACE_DIR:-$HOME/Music/Pazo}/kit-walkthrough"
mkdir -p "$work"
cd "$work"
```

Use a new work folder on repeat runs. If you use MCP for file operations, the client process must have the same `PAZO_WORKSPACE_DIR` setting. Pass paths such as `kit-walkthrough/my-kit.xml` relative to that workspace root.

### 2. Get the exact note numbers for the loaded preset

Load the real preset in the drum instrument. For example, in Bitwig Studio put **Trado** (VST3) on an instrument track, followed directly by **Drum Machine**. Load the Drum Machine preset you want to keep. Select the kick and snare pads and read their individual trigger assignments from this preset. For another drum instrument, use its pad assignments, preset/keymap export or the matching manufacturer's assignment table. Write down the actual preset name, instrument and version, MIDI mode, routing and how the instrument receives channels. Keep a screenshot or excerpt reference for each pad. Where the UI shows pitches, verify the host's octave convention or use a MIDI monitor that shows numeric note-on values. Trado labels note 36 C1 and note 60 C3. Trigger each pad and identify the sound by ear.

If a screenshot is cropped, the map is for another preset, or a note name or channel is ambiguous, ask for the exact missing assignment. Wait for at least one confirmed route before creating a map. For this kick/snare song, confirm both, or agree on a smaller arrangement. For an agreed subset, list what's missing in `omissions` and use `accept_partial: true`. Keep the omitted voices out of the song. If a clip or recipe needs one later, resolve the mapping first.

### 3. Create, validate and select the note map

Save the evidence as a small text file or reference in your work folder. Have the assistant transcribe it to `mapping.json` using the [evidence fields in the product contract](TRADO-PRODUCT-CONTRACT.md#evidence-and-map-constraints). The `target` has `instrument`, `kit`, `midi_mode` and `routing`, with `version` if known. Repeat that target in `evidence.target`, set `kind: "user"` for your own assignments, and include `source` and `reference`. Give the map a `name`, then list the rows in grid order with the verified integer `out`, a pad-specific `reference`, and the matching `role` (`kick` or `snare` in this example). Keep `mapping.json` with the XML so the source survives regeneration.

Set the map's root `channel` to the verified receiver channel if the map should set it on load. Set a row's `ch` only if it uses an override. With an omitted root channel, check Trado's **Settings → MIDI OUT → Channel** and pass its number as `--instance-channel N` to the dedicated map and song commands when using inherited routes. Compare the returned effective channel and note for each row with your evidence.

```sh
pazo --profile trado trado map create mapping.json --out my-kit.xml
pazo --profile trado trado map validate my-kit.xml
pazo --profile trado trado map load my-kit.xml
```

Run the last line when you want Pazo to stage the file. `staged` records a copy to `~/Library/Application Support/Valongo Audio/Trado/Kits/my-kit.xml`. `already_staged` records a byte-identical file. If the name is taken by different bytes, choose a new stem or explicitly authorize replacement with `--overwrite`. For an older Pazo installation without staging, use Trado's **File ≡ → Open folder → Note maps** and copy your validated `my-kit.xml` into that Finder folder yourself. If the file is already there, proceed straight to selection.

In Trado, open **Settings** with the gear and click **Note map**. Under **Your note maps**, select **my-kit** or the stem you chose. Save existing work before accepting a warning about rows losing steps. Cancel if you want to preserve those rows. Verify row labels, notes and channels in Trado. With the transport running, click each row's icon once and listen for the corresponding pad, including any override channel. Fix a mismatch before proceeding. MIDI pitch and channel can also be checked with the host's MIDI monitor or with the exported notes.

For the equivalent MCP calls, use `create_trado_note_map` with `relative_path` and the JSON object as `mapping`, `validate_trado_note_map` with that path, and `load_trado_note_map` with that path when you want the copy. The native menu selection is the same.

### 4. Generate, import and play the song

For two confirmed `kick` and `snare` roles, create this input in the work folder. Change the parts only to use verified routes.

```sh
cat > song.json <<'JSON'
{
  "schema": 1,
  "type": "song",
  "name": "Kit Walkthrough",
  "parts": [
    {
      "name": "Opening", "bars": 1, "length": 16, "groove": {"rate": "1/16"},
      "rows": [
        {"instrument": "kick", "steps": "1000100010001000"},
        {"instrument": "snare", "steps": "0000100000001000"}
      ]
    },
    {
      "name": "Ending", "bars": 1, "length": 16, "groove": {"rate": "1/16"},
      "rows": [{"instrument": "kick", "steps": "1000000000000000"}]
    }
  ]
}
JSON
pazo --profile trado trado song generate song.json --map my-kit.xml --out kit-walkthrough.tradosong
pazo --profile trado validate kit-walkthrough.tradosong
```

Check generation's `used_instruments` against your verified routes. With MCP, pass the song object as `song` to `generate_trado_song` with `map_path` and a fresh `relative_path`, then call `validate_asset` with the generated path. If native validation is unavailable, the import and playback below provide the host check. Keep the map XML and song file together.

With the map active, choose Trado **File ≡ → Import song from file...** and select `kit-walkthrough.tradosong`. Confirm whole-song loading if prompted. In Trado's gear panel under **SONG**, select **Song** in **Loop | Song**. Select **Opening**, set the DAW to 4/4 at a comfortable tempo, enable Trado **Sync** and start the host transport from the beginning with a timeline long enough for both parts. Hear the four kicks and two snares in the first bar, then the single downbeat kick in the second. Confirm the transition and check for silent, wrong or doubled pads and any hanging notes after stopping.

Use the route for the host you're checking.

- **Bitwig Studio** uses the same instrument track and device order from step 2 (**Trado** → **Drum Machine** with the chosen kit).
- **Logic Pro** uses the drum track's **MIDI FX → Audio Units → Valongo Audio → Trado MIDI** slot before the kit instrument. A MIDI region can be made from Trado's export. Use **Sync** off to audition that region alone.
- **Studio Pro** uses **Trado** as an insert FX on a source track and **Trado / MIDI out 1** as the MIDI input of a separate drum instrument track. Keep the transport running even for row audition.
- **Ableton Live** uses **Trado** on a MIDI track. On the drum track, use **MIDI From** to select the Trado track and monitor the receiving track.

In Trado use **File ≡ → Export .mid → Whole song (2b)...** for this example. The number in the menu is the current song length. **All parts to folder...** writes separate files. You can also drag the **.mid** handle into your DAW for a part. Import the whole-song file onto a drum instrument track with the same preset. Silence the live Trado playback while auditioning the exported clip. Check the two bars, per-pad pitches, effective channels where the host preserves them, and musical feel. If the host remaps channels during import, record that separately from the contents of the MIDI file.

### 5. Pull, edit, verify and save

1. In Trado's gear panel under **SONG**, enable **Pazo Link**, including in the Trado-only setup. Stop playback for the first edit. Ask your MCP client to Pull with `read_live_session` (empty arguments). Choose the target Trado instance by ID and track or song name. Record the ID. If the pull is partial, pull again before editing. If Link is unavailable, check the helper reported by `doctor` and that the open instance has **Pazo Link** enabled. You can continue with the song file and manual edits during a bridge outage.
2. Call `read_live_part` with that `id` and `part: 1`. Record `edit_rev`, the kick row path and its steps. Confirm the active map, kit and effective channel in the host. For the example song, the kick's second sixteenth is empty. If the returned row path is `1/kick`, pass these arguments to `apply_live_edit`, replacing the ID with the one from Pull. Use your actual row path if it differs.

   ```json
   {"edits":[{"id":"INSTANCE_ID","ops":[{"op":"set","path":"1/kick/2","value":1}]}]}
   ```

3. Check for `applied` when stopped and record the `edit_id`. Pull again and re-read part 1. Confirm a fresh `edit_rev`, the new step and the untouched rows and part 2. Start playback and hear the extra kick just after the opening downbeat. To test a queued edit, set **File ≡ → This part → Bar** and temporarily set **Loop | Song** to **Loop** on **Opening**. While it plays, pull and turn on a different empty step, such as kick step 3. Record the acknowledgement. If it reports `queued`, let playback cross the bar line, then pull again and verify the grid, revision and extra hit. Check undo with `revert_live_edit` and that edit's ID before making another edit. Pull and listen again. For a conflict test, pull, make a manual grid change in Trado, then send a different edit based on that pull. Expect `conflict` with your manual change intact. Pull again and review. Restore **Song** mode before saving.
4. Save the edited song in Trado with **File ≡ → Save song as...** or use **Presets → Save file...** to choose an explicit file location. Link edits the current in-memory song. Use **File → Save As...** in the DAW to save a test copy of the project. Close and reopen the project and verify the kit preset, selected map, note and channel assignments, Song Mode, part lengths, edited step and audible hit. Pull again from the reopened instance using the ID it reports now. As a separate portability check, select the same map in a fresh Trado instance and import the saved song. Compare the grid and listen again.
