# Nightscout Extended

A Home Assistant custom integration that extends the core Nightscout data with AAPS/OpenAPS values and profile-derived entities.

## Installation with HACS

1. Add `https://github.com/djtremolo/ha-nightscout-extended` as a custom HACS integration repository.
2. Download **Nightscout Extended** in HACS.
3. Restart Home Assistant.
4. Add **Nightscout Extended** from **Settings > Devices & services > Add integration**.

## Configuration

Enter the base URL of your Nightscout server and, when required, its API key. Choose `mg/dL` or `mmol/L` for glucose display values.

Do not append an API token to the URL. Configure it in the API key field.

## Entities

The integration can provide:

- Current and predicted blood glucose
- BG trend, delta, and reading timestamp
- Target high, target low, and target midpoint
- Insulin on board and carbs on board
- Suggested, effective, pump profile, and scheduled profile basal
- Zero temporary basal status
- Adjusted insulin sensitivity
- SMB enacted
- Profile carb ratio

Available entities depend on which Nightscout collections and OpenAPS/AAPS fields your server exposes. Missing optional data does not prevent the core glucose sensor from loading.

## Security

Nightscout credentials belong in the Home Assistant config entry. This repository does not contain or accept an `.env` file, server URL, token, or patient data.

## Upstream relationship

This custom integration is based on the Home Assistant Core Nightscout integration and is distributed independently for HACS users.
