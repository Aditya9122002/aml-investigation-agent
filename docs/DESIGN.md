# Design

The website's design contract. The format and craft rules come from
[open-design](https://github.com/nexu-io/open-design) (Apache-2.0). The look is our own.

## Idea

An investigator reads a claim and asks "says who?". So the whole site is built around one gesture:
select a claim's source, and a yellow highlighter marks the claim, its evidence and the money
lines behind it. Claims are on the left, proof is on the right.

## Colour

| Token | Value | Use |
|---|---|---|
| `--band` | `#0c3f50` | The deep petrol frame: page top, main buttons, the decision panel |
| `--bg` | `#eef3f4` | Page |
| `--surface` | `#ffffff` | Cards, tables, fields |
| `--fg` | `#11252d` | Text |
| `--muted` | `#4b606a` | Labels, dates |
| `--border` | `#d2dde1` | Lines between rows |
| `--mark` | `#ffe14a` | **Only** for the proof that is selected now |
| `--escalate` | `#a62f14` | Escalate and its reasons, errors |
| `--close` | `#0f6647` | Close and its reasons |

Yellow is never decoration. If something is yellow, it is the proof you asked for. The only
exception is the dot in the logo. All text pairs pass WCAG AA (at least 4.5:1).

## Type

One family, Archivo, in two widths. Normal width for reading. Narrow (80 to 86%) for headings, IDs
and account numbers, because those are long. Three weights: 400, 550 and 650. Numbers in tables
line up (`tabular-nums`).

## Layout

- Every page starts with the petrol band. It says where you are and what is already known. The
  answer sits on a white card that overlaps the band, so the eye lands there first.
- Home: the first screen is the product itself. A real result is on the page, and picking a source
  lights up its money.
- Reports: claims left, proof right. The proof side stays in view while you read. On a phone, the
  proof opens as a sheet at the bottom of the screen, and only after a tap.
- Money map: who paid in on the left, who was paid on the right. Line thickness is the amount, and
  both sides use the same scale. A loop of money is drawn as a ring instead.
- The decision panel uses the petrol colour again, because it is the place where a person acts.
- Alert types have small drawings: lines that join, lines that split, a line that passes through.

## States

Every page has a loading, an empty and an error state. Loading explains itself after 8 seconds,
because a free database can be asleep. Errors say what to do next.

## Do not

- Use yellow for buttons, badges or backgrounds.
- Show numbers that no eval produced.
- Put cards inside cards, or a coloured stripe on the side of a card.
- Animate anything except a change the user just caused. The one exception: the money flows in once
  when the home page opens. Respect reduced motion.
