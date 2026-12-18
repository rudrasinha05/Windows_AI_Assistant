# UI Design System

Defined in `src/silvi/desktop/visualizations/theme.py` ("Windows 11 Fluent + Futuristic Telemetry").

## Color Tokens

| Token | Hex | Usage |
| :--- | :--- | :--- |
| `INK` | `#070B14` | Primary window/page background |
| `SURFACE` | `#101827` | Cards, sidebar, table headers |
| `SURFACE_HI` | `#162238` | Hover and active nav states |
| `LINE` | `#1F2E4A` | 1px hairline borders |
| `TEXT` | `#E8F2FF` | Primary text |
| `SUBTLE` | `#8EA4C8` | Secondary labels and inactive nav |
| `CYAN` | `#35D7FF` | Default accent, `listening` state |
| `BLUE` | `#537BFF` | `speaking` state |
| `VIOLET` | `#9775FA` | `thinking` state |
| `TEAL` | `#2DD4BF` | Optional accent |
| `AMBER` | `#F59E0B` | `working` / `reconnecting` state |
| `RED` | `#F87171` | `error` / danger actions |

Selectable accents (`ACCENTS`): `Cyan`, `Electric Blue`, `Violet`, `Teal`.

## State Mapping (`STATE_COLORS` / `STATE_LABELS`)

- `standby` / `idle` -> `#5B6F93` (`STANDBY`)
- `starting` -> `#5B6F93` (`STARTING`)
- `listening` -> `CYAN` (`LISTENING`)
- `thinking` -> `VIOLET` (`THINKING`)
- `speaking` -> `BLUE` (`SPEAKING`)
- `working` -> `AMBER` (`WORKING`)
- `muted` -> `#FB7185` (`MUTED`)
- `reconnecting` / `offline` -> `AMBER` / `#64748B` (`RECONNECTING`)
- `error` -> `RED` (`ERROR`)

## Typography & Surfaces

- **Display Font**: `Segoe UI Variable Display` (fallback `Segoe UI`, `Inter`, `DejaVu Sans`), `20pt` (`#h1`), `12.5pt` (`#h2`).
- **Body Font**: `Segoe UI Variable Text`, `10pt`, `PreferNoHinting`.
- **Cards**: `12px` border radius, `1px solid #1F2E4A`, `16px` horizontal / `14px` vertical padding.
- **Buttons**: `8px` radius; primary CTA uses `ACCENT` fill with `INK` text.
