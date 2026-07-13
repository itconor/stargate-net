# Sound effects — fetched automatically at build

These fan-use audio assets are **not committed to this repo**. The add-on's
Docker build downloads them from their original public sources
(see `stargate_gate/Dockerfile`):

| file               | source                                              | used for              |
|--------------------|-----------------------------------------------------|-----------------------|
| `chevron.mp3`      | RafaelDeJongh/cap_resources                         | outgoing chevron lock |
| `gate_open.mp3`    | RafaelDeJongh/cap_resources                         | kawoosh / establish   |
| `gate_travel.mp3`  | RafaelDeJongh/cap_resources                         | wormhole ambient loop |
| `gate_close.mp3`   | RafaelDeJongh/cap_resources                         | shutdown              |
| `dial_fail.mp3`    | RafaelDeJongh/cap_resources                         | failed dial           |
| `unscheduled.mp3`  | adcox/stargate-dialing-computer                     | incoming klaxon       |
| `chevron_in.mp3`   | adcox/stargate-dialing-computer                     | incoming chevron lock |

For local development, run the same downloads by hand into this directory.
