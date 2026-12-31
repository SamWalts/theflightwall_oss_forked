# FlightWall build plan

**Outcome:** a securely mounted 160×32 WS2812B FlightWall using the original parts layout: twenty 16×16 panels, one classic ESP32, one 5 V supply rated above 20 A, and a 3.3 V to 5 V data level shifter. Verify colors, orientation, and operation before mounting. Flight software is a separate final milestone.

Use the [shopping list](flightwall-shopping-list.md) for purchases and the original [README component list and wiring diagram](../README.md#component-list). This plan follows the original single-supply parts list and does not add fuse blocks or fuse steps. The original documentation does not specify wire gauge, power distribution hardware, branch protection, or a measured load budget. Confirm those ratings against the actual panels, supply, connectors, and wire before connecting the full wall. Do not infer a safe wiring design from the supply's current rating alone.

Allow roughly **four to six work sessions / 12–20 hours of hands-on work**, plus shipping, printing, and any new soldering practice. That is a planning allowance, not a deadline. Stop at each pass condition before scaling up.

## Session 1: identify parts and prepare a one-panel order

**Time:** approximately 1–2 hours, excluding delivery.

- Read the original component list and inspect the wiring diagram. Identify +5 V, GND, DIN, DOUT, and GPIO25 on the actual parts.
- Inventory what you own. Reuse the existing Pi/receiver and suitable tools.
- Order one panel, ESP32, level-shifter parts, wire and connectors for the one-panel test, and essential tools. Use a current-limited 5 V bench supply or other appropriately protected low-current source for practice.
- Check panel connector and pixel-order documentation, and the selected supply and connector ratings. Plan to return incompatible parts rather than adapting them blindly.
- Install VS Code/PlatformIO and open the [standalone bench project](examples/wiring-test/README.md).

**Pass condition:** actual parts match the intended panel and board specifications; the ESP32 exposes GPIO25; panel pinouts and the low-current practice supply are identified.

## Session 2: learn the meter and light one panel

**Time:** approximately 2–4 hours, including soldering practice if needed.

- Practice DC-voltage and unpowered continuity measurements. Keep the meter's amps sockets empty unless you are trained to use them for the intended measurement.
- Assemble the level-shifter circuit using the selected part's datasheet and verify its pinout. Keep it close to the first panel.
- Check polarity, connections, and DIN/DOUT before powering the panel from the current-limited practice supply.
- Build/upload **`panel1`**. Test colors, dim white, pixel 0/1, corners, and border.
- Record voltage under dim white, LED color order, and physical pixel orientation.

**Pass condition:** every LED responds, geometry and colors match, voltage stays within the panel's limits, and the setup runs without resets or unstable connections. Resolve failures here before scaling up.

## Session 3: make a four-panel module and order the remaining hardware

**Time:** approximately 2–3 hours, excluding delivery.

- After the one-panel test passes, order three matching panels and complete P1–P4. P1→P2→P3→P4 data wiring forms the first two columns.
- Follow the original wiring diagram for power and data connections. Confirm the selected wire and connectors are rated for the actual current and route length.
- Build/upload **`panel4`**. Verify the walk sequence and 2×2 module's corners and border.
- Measure voltage at each panel under dim white. Check current with a suitable DC clamp meter if available.
- Once the four-panel module passes, order the remaining sixteen matching panels and the original-design full-wall supply and distribution materials.

**Pass condition:** the four-panel module is stable and correctly mapped, with its wiring and measured voltages documented. The full-wall supply and distribution parts have documented ratings for the intended load.

## Session 4: prepare the full structure and power distribution

**Time:** approximately 3–5 hours.

- Measure the actual panels and complete assembly before cutting supports or backer. Trial-fit brackets and spacers first.
- Build the single-supply distribution layout using appropriately rated conductors, connectors, and distribution hardware selected for the measured load and wiring lengths.
- Verify the supply's output polarity and voltage before connecting panels. Keep all work disconnected while making or changing wiring.
- Test each four-panel section using `panel4`, moving the ESP32 and level shifter only while power is disconnected.
- Move the prototype level shifter to soldered perfboard or a correctly specified preassembled board. Fit its cover and strain relief.
- Mount the distribution hardware, supports, and wires. Keep exposed conductors inaccessible and metal hardware clear of electrical connections and ventilation paths.

**Pass condition:** all five four-panel sections pass individually; distribution wiring, connector ratings, and voltage readings are documented; no exposed conductors or loose connections remain.

## Session 5: connect and commission all twenty panels

**Time:** approximately 2–3 hours, including the supervised run.

- Follow the original wiring diagram and the panel numbering/orientation established during the four-panel test. Connect P1→…→P20 in the vertical column snake.
- Make the power connections according to the verified single-supply distribution layout. Confirm polarity and continuity before connecting the panels.
- Build/upload **`panel20`**. Use `walk`, `corners`, `border`, and dim color/white tests.
- Measure voltage at every panel under load, moving clips only with power off. Investigate voltage loss or instability. Do not raise supply voltage to compensate.
- Supervise at least 30 minutes of dim-pattern operation. Power down and inspect connections, covers, and strain relief.

**Pass condition:** P1–P20 are in order, all colors, corners, and borders are correct, every panel voltage passes, and there are no resets, flickering, or signs of overheated connections.

## Session 6: flight software, mounting, and handover

**Time:** approximately 2–3 hours for current firmware setup and mounting; any remaining local-Pi feature implementation is additional.

- Keep the bench project as a known-good electrical test. Upload production with the physical **`esp32dev`** environment, GPIO25, 10×2 tiles, and brightness settings validated for the actual supply and wiring.
- Configure Wi-Fi and `RPI_BASE_URL` using [local firmware setup](../firmware/README.md#local-flight-data). The current firmware polls the Pi's `/v1/flights` endpoint with no cloud fallback. BLE configuration, airline/logo enrichment, and other follow-up work remain in the [local-Pi plan](flightwall-local-plan.md).
- Run the display on the table first. Verify Pi/LAN/receiver operation and the separate offline acceptance checklist. A successful wiring test does not establish software integration or finish remaining software milestones.
- Weigh the complete assembly. Choose appropriate structural mounting, check for utilities before drilling, and have help lifting it.
- Use the approved power strip and ESP32 USB charger for normal use. Keep the disconnect accessible.
- Leave a labeled wiring photograph, supply and connector specifications, voltage record, and firmware settings with the wall.

**Pass condition:** securely mounted wall, accessible disconnect, stable chosen flight display, reproducible bench test, and a complete build record.

## Fill in this commissioning sheet

Keep an electronic copy or print this section. Supply output values are unloaded; panel values are measured at each panel input under the bench program's dim white pattern.

| Section | Supply model / measured output | Panels / measured input voltage | Result / corrections |
| --- | --- | --- | --- |
| A | ___ / ___ V | P1 ___ V; P2 ___ V; P3 ___ V; P4 ___ V | ___ |
| B | ___ / ___ V | P5 ___ V; P6 ___ V; P7 ___ V; P8 ___ V | ___ |
| C | ___ / ___ V | P9 ___ V; P10 ___ V; P11 ___ V; P12 ___ V | ___ |
| D | ___ / ___ V | P13 ___ V; P14 ___ V; P15 ___ V; P16 ___ V | ___ |
| E | ___ / ___ V | P17 ___ V; P18 ___ V; P19 ___ V; P20 ___ V | ___ |

```text
Builder/date:                         __________________________
Panel make/model + connector pinout:   __________________________
Supply model / documented output:      __________________________
Distribution hardware and ratings:     __________________________
Power-wire gauge + longest feed:       __________________________
ESP32 board + GPIO25 header location:  __________________________
Color order + matrix mapping changes:  __________________________
Firmware brightness setting:           __________________________
Walk / colors / corners / border:      __________________________
30-minute run / post-run inspection:   __________________________
Mounted weight + hanging system:       __________________________
Flight software + acceptance result:   __________________________
Disconnect location / photo location:  __________________________
```

When servicing, disconnect the LED supply and ESP32 USB before opening covers or changing wiring. Verify stored voltage has fallen before handling connections. Re-run the bench checks after a panel, connector, supply, mapping, or brightness change.
