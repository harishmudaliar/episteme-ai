# UI audit — Phase 00

## Source inspected

The workspace contains the extracted Stitch design at `stitch_episteme_ai_researchgraph/` (`code.html`, `DESIGN.md`, `screen.png`). The requested ZIP was not present, so the extracted export is the available source. `code.html` is a mobile-first ResearchGraph canvas mockup; `DESIGN.md` specifies the broader system.

## Patterns to preserve

- White application surfaces and a light off-white canvas (`#F7F9FC`), with hairline slate borders.
- Deep indigo (`#4338CA`) for primary actions and selected states.
- Inter typography and JetBrains Mono for identifiers and technical values.
- Graph as a large central canvas, with compact semantic node cards, visible relationships, and a contextual right inspector.
- Semantic accents: papers blue, questions violet, datasets teal, runs amber, findings green, errors rose.
- Compact controls, restrained elevation, 8px spacing rhythm, 4–8px component radii.
- Responsive single-column behavior on narrow screens.

## Audit decisions

- Use Graph, Sources, Runs, Activity as the main workspace navigation. Keep Research Memory under Runs and expose related memory from graph selection.
- Use a shared centered auth layout for sign in and sign up.
- Keep the useful three-pane desktop composition; remove mobile-specific mock counters, fake active-agent claims, duplicate summaries, and inert controls.
- Keep demo data behind an explicit Open demo workspace action. New workspaces are empty.
- Ensure visible controls map to working application actions.
