# Onkyo Extras

Receiver settings for Home Assistant that the core [Onkyo integration](https://www.home-assistant.io/integrations/onkyo) does not expose. It runs next to the core integration and leaves it untouched.

So far it adds one entity, **Audio selector**: which audio signal the receiver uses for the current input (Analog, HDMI, Coaxial/optical, ARC, …). It is the receiver's *Audio Select* setting, eISCP command `SLA`.

## Install

1. In HACS, add `https://github.com/Tyderion/onkyo-extras` as a custom repository of type *Integration*, then install **Onkyo Extras**.
2. Restart Home Assistant.
3. *Settings → Devices & services → Add integration → Onkyo Extras*. Pick the receiver the Onkyo integration already set up, or enter its address, then untick the Audio Selector values your receiver does not have.

Requires Home Assistant 2026.10 or newer.

## Using it

The entity is a normal `select`:

```yaml
action: select.select_option
target:
  entity_id: select.tx_nr686_audio_selector
data:
  option: hdmi
```

Options: `auto`, `multichannel`, `analog`, `ilink`, `hdmi`, `coax_optical`, `balance`, `arc`, `none`.

The receiver stores Audio Select **per input**. The entity always shows the value of the input that is active right now, and setting it changes only that input. To set it per input from an automation, react to the media player's `source` changing.

Not every receiver has every value. Setup asks which ones yours has, and *Configure* on the integration changes that later.

## How it works

The integration opens its own network connection to the receiver (eISCP, TCP 60128), next to the core integration's. The receiver accepts several connections and sends its status messages to all of them. The integration reads the setting again whenever the input changes or the receiver powers on.

It uses [aioonkyo](https://github.com/arturpragacz/aioonkyo), the library the core integration uses. aioonkyo has no `SLA` support yet; it passes codes it does not know through as raw messages, and this integration types them.

## Device

The core Onkyo integration creates no device today, so the entity starts on a device of its own. Once core creates one ([home-assistant/core#183010](https://github.com/home-assistant/core/pull/183010)), the entity moves onto core's device on the next restart and keeps its ID and any name you gave it.

## Tested on

- Onkyo TX-NR686

Reports from other models are welcome in the issues, especially which values they support.

## Development

```sh
uv sync
uv run pytest
uv run ruff check .
```

To release, bump `version` in `custom_components/onkyo_extras/manifest.json`, then publish a GitHub release tagged `v<version>`. A release whose tag doesn't match goes back to draft.

## License

GPL-3.0, like aioonkyo.
