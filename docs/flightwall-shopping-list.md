# FlightWall shopping list

This list keeps the original project's parts and adds practical mounting accessories and tools. The original build uses twenty 16×16 LED panels, one classic ESP32, one 5 V supply rated above 20 A, and one 3.3 V to 5 V level shifter. See the original [component list and wiring diagram](../README.md#component-list) and the [build plan](flightwall-build-plan.md).

The original documentation does not identify the exact level-shifter model, power-distribution parts, wire sizes, connector ratings, or measured current. Match those items to the actual panels and supply. Retail listings and ratings should be checked before purchase.

## Original parts

| Item | Quantity | Specification / example |
| --- | ---: | --- |
| LED matrix panels | **20**, optional 1 spare | 16×16, 256 RGB LEDs, 5 V WS2812B-compatible. Confirm panel dimensions, pixel order, power connector and pinout. [Original project's AliExpress listing](https://www.aliexpress.us/item/2255800358269772.html) |
| ESP32 development board | **1** | Classic ESP32 board, such as the original [HiLetgo R32 D1](https://www.amazon.com/HiLetgo-ESP-32-Development-Bluetooth-Arduino/dp/B07WFZCBH8). Confirm the actual board has the GPIO used by the firmware. |
| LED power supply | **1** | Regulated 5 V DC supply rated above 20 A, matching the original list. Use a factory-enclosed supply with the correct local mains cord. The original linked [supply example](https://www.amazon.com/dp/B07KC55TJF) has not been verified for current availability or suitability. |
| Logic level shifter | **1** | 3.3 V to 5 V level shifter, as listed in the original parts. The original list does not name a model. Confirm it supports the panel data signal and the ESP32/panel wiring before purchase. |
| Supports | **2** | Six-foot wooden trim pieces, cut to the measured assembly width, as in the original list. |

## Mounting and wiring accessories

These items support the original parts and layout. Quantities depend on the panels' supplied cables, the measured assembly, and the chosen supply's terminals.

| Item | Quantity | Specification |
| --- | ---: | --- |
| Backer or printed brackets | 1 assembly | Original options are 3D-printed brackets, MDF, or cardboard. For a permanent wall, use a rigid backer or the printed brackets with suitable supports. Measure panels before cutting or printing. |
| Panel and support fasteners | As needed | Screws, spacers, and other hardware that fit the selected panels, brackets, supports, and wall. |
| Main power wire | **5 m red + 5 m black** | **12 AWG stranded copper** for the supply-to-distribution runs. Buy at least 5 m of each color so there is extra for routing and termination. Use distribution points across the wall instead of carrying the full supply current through one panel or one daisy-chain path. |
| Panel power wire | **25 m red + 25 m black** | **16 AWG stranded copper** for short feeds from distribution points to panels. This allows about 1 m per panel conductor plus extra. |
| Inter-panel data/ground wire | **10 m two-conductor cable** | **22 AWG stranded copper**, for short data and ground links only. Do not use it for panel power. Buy a spool if that is the available size. |
| Distribution connectors and terminals | As needed | Rated for the actual current, wire gauge, run length, and supply terminals. Confirm ratings and fit before purchase. |
| Panel power pigtails | Up to 20 pairs, if not supplied | Must match the actual panel connector, pinout, and current requirements. |
| Inter-panel data cables | Up to 19 links, if not supplied | Must match the panel's data connectors and pinout. |
| Heat-shrink or suitable wire insulation | 1 assortment | For insulated splices and cable ends, as applicable. |
| Cable restraints and labels | As needed | Strain relief and panel/wire identification for the finished assembly. |
| Wall hanging hardware | 1 set | Choose for the wall material and the measured weight of the complete assembly. |

## Tools

Reuse tools you already own when suitable.

| Tool | Use |
| --- | --- |
| Digital multimeter with test leads | Check supply voltage, polarity, and continuity before connecting panels. |
| Wire stripper and side cutters | Prepare and trim conductors. Match the stripper to the wire sizes selected. |
| Screwdrivers | Fit the supply terminals, connectors, and mounting hardware. |
| Crimp tool | Needed only if the selected connectors require crimping and are not purchased pre-terminated. |
| Soldering iron, solder, and suitable ventilation | Needed only if the chosen panels or wiring require soldered connections. |
| Tape measure, level, and marker | Measure and lay out the panel assembly and supports. |
| Drill, bits, and stud finder | Needed if the chosen mounting method requires drilling. |
| Safety glasses | Use when cutting, drilling, or soldering. |

## Useful setup items

- A computer with USB and a data-capable cable for the ESP32 board.
- USB-port adapters if needed for the computer.
- A suitable power strip for the LED supply and ESP32 power during setup.
- A 3D printer only if printing the original brackets. Printing can also be arranged elsewhere.

The original list does not document a fuse arrangement or detailed power-distribution design. The wire quantities above assume a roughly 1.6 m wide 10 × 2 layout, distributed main feeds, and short panel branches. Confirm the actual routing and connector ratings against the purchased panels and supply before powering the complete wall. The 20 A supply rating is not a brightness or current limit for the LEDs.

## Budget and ordering

Costs depend on panel choice, supply, mounting materials, tools already owned, and shipping. Check the selected parts' voltage, current, connector pinout, cable length, and mounting fit before ordering. Buy the panels in a consistent batch where possible.
