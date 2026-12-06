# LibertéWatts for Home Assistant (unofficial)

Follow and join [LibertéWatts](https://www.libertewatts.fr/) electricity-saving challenges ("défis d'effacement") from Home Assistant.

> **Unofficial.** This project is not affiliated with, endorsed by or supported by LibertéWatts or Infotel. It uses the same private API as the mobile app, which can change or stop working at any time. Use at your own risk and within the LibertéWatts terms of use.

## Features

| Entity | Description |
|---|---|
| Points | Current WattE balance; attributes: euro value, points this week, kWh / € / CO₂ saved, points by source |
| Challenges joined / validated, Success rate | Your challenge statistics |
| Streak | Current streak; attributes: record, last results |
| Next challenge / Next joined challenge | Start time (timestamp) with challenge details as attributes |
| Challenges to accept | Number of upcoming challenges you have not joined, listed in attributes |
| Challenge running | On while a challenge you joined is in progress — handy to drive heating or appliances |
| Auto-accept challenges (switch) | Joins eligible challenges automatically |
| Challenges (calendar) | Every listed challenge: ✅ joined, 🔔 to accept, 🏆 won, ⏭️ missed. **Deleting a joined event leaves the challenge** |
| Upcoming challenges (to-do list) | One item per challenge you can still join: **tick to join, untick to leave** |

A challenge you leave by hand (calendar, to-do list or action) is remembered: auto-accept will not join it again.

- **Auto-accept rules** (integration options): allowed start hours, minimum lead time (joining more than 30 min ahead gives full points; default 35 min), polling period (default 30 min).
- **Actions**: `libertewatts.accept_challenge` and `libertewatts.remove_challenge` (by challenge `id`, shown in the sensor attributes).
- **Event** `libertewatts_challenge_accepted` fired when a challenge is joined.
- **Sign-in problems show up in Settings → Repairs**: if the session is no longer valid (password changed, signed out…), a repair lets you sign in again in place; the standard re-authentication prompt is offered too.
- Your password is never stored: only the session (refresh) token is kept.

## Installation

### HACS

1. HACS → ⋮ → *Custom repositories* → add `https://github.com/corentin-ballot/ha-libertewatts`, type *Integration*.
2. Install **LibertéWatts (unofficial)**, then restart Home Assistant.
3. Settings → Devices & services → *Add integration* → **LibertéWatts**, and sign in with your app email and password.

### Manual

Copy `custom_components/libertewatts` into your `config/custom_components/` folder and restart Home Assistant.

## Example: drive heating during challenges

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.libertewatts_defi_en_cours   # "challenge_running"
actions:
  - action: climate.set_preset_mode
    target: { entity_id: climate.living_room }
    data:
      preset_mode: "{{ 'eco' if trigger.to_state.state == 'on' else 'comfort' }}"
```

## Development

```bash
pip install pytest-homeassistant-custom-component
pytest
```

## License

MIT
