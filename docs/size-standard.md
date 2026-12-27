# Size standard

One set of sizes for every page and screen width. They live at the top of `app/static/app.css`.
Use the variables, not new numbers. A test (`tests/test_size_standard.py`) fails on a new one-off size.

## Text

| Variable | Size | For |
| --- | --- | --- |
| `--fs-xs` | 12px | Tab bar labels, chart labels, badges. Nothing you have to read closely. |
| `--fs-sm` | 14px | Secondary text: hints, a row's second line, small buttons, chips. |
| `--fs-md` | 16px | Body text, rows, inputs, buttons. The default. |
| `--fs-lg` | 18px | Amounts in rows and totals. |
| `--fs-xl` | 20px | Card titles. 18px on phones. |
| `--fs-2xl` | 24px | Page titles. 22px on phones. |
| `--fs-3xl` | 34px | A big number on its own, like net worth or the payday amount. |

The Left to spend number keeps its own fluid size, since it's the one thing meant to be huge.
Large text in Settings scales all of these together.

## Controls

| Variable | Height | For |
| --- | --- | --- |
| `--ctl` | 44px | Buttons and fields. Same as `--tap`, the smallest thing you can tap. |
| `--ctl-sm` | 40px | Small buttons, chips, pills. An invisible ring still makes them 44px to tap. |
| `--ctl-lg` | 52px | The main action in a sheet or form, and the sign-in fields. |

## Corners

`--r-sm` 10px for controls and rows, `--r-md` 16px for cards and sheets, `--r-lg` 24px for the big
cards, `--r-pill` for chips. Grouped lists sit in a tray: `--r-tray` 14px for the tray, `--r-row` 11px for each row in it. Circles stay 50%, and hairline corners (2 to 6px) stay as they are.

## Spacing

`--s1` 6px, `--s2` 10px and `--s3` 14px inside things, `--gap` between cards and `--pad` inside a card.
Both flex with the screen between 16px and 24px.

## Left alone on purpose

The welcome receipt keeps its receipt sizes, code text is `.85em` of its line, and the hero numbers stay fluid.
