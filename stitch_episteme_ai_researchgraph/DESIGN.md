---
name: Episteme Neo-Scholar
colors:
  surface: '#f9f9ff'
  surface-dim: '#cedaf4'
  surface-bright: '#f9f9ff'
  surface-container-lowest: '#ffffff'
  surface-container-low: '#f0f3ff'
  surface-container: '#e7eeff'
  surface-container-high: '#dfe8ff'
  surface-container-highest: '#d7e3fd'
  on-surface: '#101c2f'
  on-surface-variant: '#464554'
  inverse-surface: '#253145'
  inverse-on-surface: '#ecf0ff'
  outline: '#777586'
  outline-variant: '#c7c4d7'
  surface-tint: '#5148d7'
  primary: '#2a14b4'
  on-primary: '#ffffff'
  primary-container: '#4338ca'
  on-primary-container: '#c1beff'
  inverse-primary: '#c3c0ff'
  secondary: '#505f74'
  on-secondary: '#ffffff'
  secondary-container: '#d4e4fd'
  on-secondary-container: '#56657b'
  tertiary: '#00423c'
  on-tertiary: '#ffffff'
  tertiary-container: '#005c54'
  on-tertiary-container: '#69d6c9'
  error: '#ba1a1a'
  on-error: '#ffffff'
  error-container: '#ffdad6'
  on-error-container: '#93000a'
  primary-fixed: '#e3dfff'
  primary-fixed-dim: '#c3c0ff'
  on-primary-fixed: '#100069'
  on-primary-fixed-variant: '#372abf'
  secondary-fixed: '#d4e4fd'
  secondary-fixed-dim: '#b8c8e0'
  on-secondary-fixed: '#0c1c2e'
  on-secondary-fixed-variant: '#39485c'
  tertiary-fixed: '#89f5e7'
  tertiary-fixed-dim: '#6bd8cb'
  on-tertiary-fixed: '#00201d'
  on-tertiary-fixed-variant: '#005049'
  background: '#f9f9ff'
  on-background: '#101c2f'
  surface-variant: '#d7e3fd'
typography:
  headline-xl:
    fontFamily: Inter
    fontSize: 36px
    fontWeight: '600'
    lineHeight: 44px
    letterSpacing: -0.025em
  headline-xl-mobile:
    fontFamily: Inter
    fontSize: 28px
    fontWeight: '600'
    lineHeight: 36px
    letterSpacing: -0.02em
  headline-lg:
    fontFamily: Inter
    fontSize: 28px
    fontWeight: '600'
    lineHeight: 36px
    letterSpacing: -0.02em
  headline-lg-mobile:
    fontFamily: Inter
    fontSize: 22px
    fontWeight: '600'
    lineHeight: 30px
    letterSpacing: -0.015em
  headline-md:
    fontFamily: Inter
    fontSize: 20px
    fontWeight: '600'
    lineHeight: 28px
    letterSpacing: -0.015em
  headline-sm:
    fontFamily: Inter
    fontSize: 16px
    fontWeight: '600'
    lineHeight: 24px
    letterSpacing: -0.01em
  body-lg:
    fontFamily: Inter
    fontSize: 16px
    fontWeight: '400'
    lineHeight: 26px
    letterSpacing: -0.005em
  body-md:
    fontFamily: Inter
    fontSize: 14px
    fontWeight: '400'
    lineHeight: 22px
    letterSpacing: 0em
  body-sm:
    fontFamily: Inter
    fontSize: 12px
    fontWeight: '400'
    lineHeight: 18px
    letterSpacing: 0em
  label-lg:
    fontFamily: Inter
    fontSize: 14px
    fontWeight: '500'
    lineHeight: 20px
    letterSpacing: -0.005em
  label-md:
    fontFamily: Inter
    fontSize: 12px
    fontWeight: '500'
    lineHeight: 16px
    letterSpacing: 0.01em
  label-sm:
    fontFamily: Inter
    fontSize: 11px
    fontWeight: '600'
    lineHeight: 14px
    letterSpacing: 0.02em
  code-sm:
    fontFamily: JetBrains Mono
    fontSize: 12px
    fontWeight: '400'
    lineHeight: 18px
    letterSpacing: 0em
rounded:
  sm: 0.125rem
  DEFAULT: 0.25rem
  md: 0.375rem
  lg: 0.5rem
  xl: 0.75rem
  full: 9999px
spacing:
  gutter: 1rem
  gutter-lg: 1.5rem
  margin: 1rem
  margin-md: 1.5rem
  margin-lg: 2rem
  space-xs: 0.25rem
  space-sm: 0.5rem
  space-md: 1rem
  space-lg: 1.5rem
  space-xl: 2rem
---

## Brand & Style

This design system expresses a refined academic toolchain combining the hyper-functional velocity of Linear with the malleable knowledge-mapping of Notion and Roam Research. It is engineered for researchers, principal investigators, doctoral candidates, and intelligence analysts who synthesize complex, graph-structured literature and data.

The aesthetic philosophy centers on **Precision Modernism**:
- **Clarity over ornament:** Canvas layouts rely on deliberate typographic hierarchy and structural boundaries rather than gratuitous ornamentation.
- **Instrumental density:** Information density is high yet breathable, treating knowledge artifacts (hypotheses, papers, datasets, graph nodes) with the precision of developer tooling.
- **Calm authority:** The palette provides an unhurried, luminous foundation in daylight environments, avoiding eye strain across sustained reading, annotation, and node orchestration sessions.

## Colors

The interface employs a disciplined, light-dominant chromatic architecture built on pure optical white, muted atmospheric slates, and surgical semantic indicators:

- **Core Ground:** Pure White (`#FFFFFF`) serves as the base canvas and primary high-focus surfaces, framed by soft off-white canvas slate (`#F7F9FC`) for workspace gutters, sidebars, and graph backgrounds.
- **Primary Brand Anchor:** Deep Indigo (`#4338CA`) is reserved for primary actions, focused graph entities, and selected structural states, always pairing with crisp white typography.
- **Text & Structure Hierarchy:** Dark Slate (`#142033`) delivers high-contrast legibility for primary text and headings. Mid Slate (`#526176`) provides subdued utility for secondary metadata, timestamps, and muted labels. Structural boundaries use hairline Slate Borders (`#E2E8F0`).
- **Domain Semantic Accents:**
  - **Literature / Papers:** Royal Blue (`#2563EB`)
  - **Inquiries / Questions:** Deep Violet (`#7C3AED`)
  - **Datasets & Corpora:** Deep Teal (`#0D9488`)
  - **Runs & Experiments:** Warm Amber (`#D97706`)
  - **Findings & Validations:** Emerald (`#059669`)
  - **Anomalies & Critical Errors:** Rose (`#E11D48`)

Use semantic colors strictly as micro-accents—such as node pills, relation badges, edge indicators, and categorical tags. Never flood container backgrounds with fully saturated semantic colors; use soft, 8% to 12% alpha tints for node highlights.

## Typography

Inter serves as the primary typographic backbone across all display, narrative, and operational tiers, reinforced by JetBrains Mono for DOIs, mathematical notations, code snippets, and graph coordinates.

- **Numerics & Tabular Data:** Enable open-type feature flags `cv02`, `cv03`, `cv04`, `cv11`, and `tnum` (tabular figures) across tables, metadata lists, and statistical panels to ensure rigid alignment of quantitative values.
- **Editorial Proportions:** Academic reading modes and literature extraction sidebars lock line lengths between 60 and 72 characters, maintaining a line height of `26px` on `body-lg` to mitigate reader fatigue during deep analysis.
- **Meta & Categorical Indicators:** Micro labels (`label-sm`) default to uppercase tracking (`0.02em`) when specifying document statuses, graph node taxonomies, and execution metrics.

## Layout & Spacing

The layout operates on an immutable 8px rhythmic grid with a 4px sub-grid for high-density HUDs, node inspectors, and toolbars.

- **Workspace Anatomy:**
  - **Navigation & Entity Tree:** Collapsible left dock fixed between 240px and 280px.
  - **Knowledge Canvas / Interactive Graph:** Fluid center viewport expanding to 100% of remaining width.
  - **Contextual Inspector / Note Dock:** Right drawer at 360px (collapsible to 48px minimized rail).
- **Responsive Adaptations:**
  - **Desktop (≥1280px):** Simultaneous triple-pane workflow (Tree + Graph/Workspace + Inspector). Outer margin: `2rem`, gutters: `1.5rem`.
  - **Tablet (768px - 1279px):** Split-view with overlay inspector drawer. Canvas remains fluid; margins step down to `1.5rem`.
  - **Mobile (<768px):** Stacked single-pane paradigm. Knowledge graphs transition to indexed list views or card stacks with full-width sheets (`margin: 1rem`).

## Elevation & Depth

Visual hierarchy rejects exaggerated drop shadows, instead utilizing razor-thin hairline borders combined with ambient, low-opacity slate diffusion:

- **Level 0 (Flat Ground):** `#F7F9FC` for canvas backdrops, graph viewports, and primary structural layouts. No shadow, no border.
- **Level 1 (Panels & Work Surfaces):** `#FFFFFF` for primary cards, sidebars, reading panels, and editor sheets. Enclosed with a 1px solid border in `#E2E8F0`. Shadow: `0 1px 2px 0 rgba(20, 32, 51, 0.04)`.
- **Level 2 (Hover States & Node Cards):** Interactive elements on hover or active selection. Border: `#CBD5E1`. Shadow: `0 4px 6px -1px rgba(20, 32, 51, 0.06), 0 2px 4px -2px rgba(20, 32, 51, 0.04)`.
- **Level 3 (Modals, Command Bar & Popovers):** Elevated contextual tools (e.g., Quick Search `Cmd+K`, entity creation cards). Border: `#E2E8F0`. Shadow: `0 12px 24px -4px rgba(20, 32, 51, 0.08), 0 4px 8px -2px rgba(20, 32, 51, 0.04)`.
- **Interactive Graph Nodes:** Default node containers carry a 1px border (`#E2E8F0`) over `#FFFFFF`. When selected, the node elevates to Level 2 with a 1.5px ring colored according to its semantic entity type (e.g., `#2563EB` for literature, `#0D9488` for datasets).

## Shapes

The design system adopts a disciplined **Soft (`1`)** geometry that matches precision tools:

- **Base Components:** Input fields, buttons, dropdown triggers, and badges carry `0.25rem` (4px) corner radii, preserving crisp, modular geometry.
- **Structural Containers:** Cards, document panes, preview modules, and graph inspectors utilize `0.5rem` (8px, `rounded-lg`).
- **Overlays & Dialogs:** Command menus, floating palette docks, and modal frames use `0.75rem` (12px, `rounded-xl`).
- **Semantic Badges & Status Dots:** Micro entity tags and inline reference pills are capped at `0.25rem` (4px) to retain an architectural, non-playful aesthetic. Full circles (`rounded-full`) are strictly reserved for avatar avatars, node relation vertices, and status indicators.

## Components

### Buttons
- **Primary:** Background `#4338CA`, label `#FFFFFF`, border none. Hover: `#3730A3`. Active: `#312E81`. Radius: `0.25rem`. Height: 32px (compact), 36px (standard).
- **Secondary / Outline:** Background `#FFFFFF`, label `#142033`, border 1px solid `#E2E8F0`. Hover: `#F7F9FC` with border `#CBD5E1`.
- **Ghost / Tooling:** Background transparent, label `#526176`. Hover: background `#F1F5F9`, label `#142033`. Used across graph canvas toolbars.

### Input Fields & Search (Cmd+K)
- **Standard Input:** Background `#FFFFFF`, border 1px solid `#E2E8F0`, typography `body-md` (`#142033`), placeholder `#94A3B8`. Focus: border 1px solid `#4338CA`, subtle outline ring `0 0 0 2px rgba(67, 56, 202, 0.15)`.
- **Global Omni-Search:** Elevated modal (`rounded-xl`), `#FFFFFF` background, integrated icon prefix, keyboard shortcut tag (`#F1F5F9` background, `#64748B` mono text).

### Chips & Entity Badges
- **Semantic Entity Pill:** Height 22px, padding `0 8px`, typography `label-sm`.
  - *Paper:* Background `rgba(37, 99, 235, 0.08)`, text `#2563EB`, border 1px solid `rgba(37, 99, 235, 0.2)`.
  - *Question:* Background `rgba(124, 58, 237, 0.08)`, text `#7C3AED`, border 1px solid `rgba(124, 58, 237, 0.2)`.
  - *Dataset:* Background `rgba(13, 148, 136, 0.08)`, text `#0D9488`, border 1px solid `rgba(13, 148, 136, 0.2)`.
  - *Experiment:* Background `rgba(217, 119, 6, 0.08)`, text `#D97706`, border 1px solid `rgba(217, 119, 6, 0.2)`.
  - *Result:* Background `rgba(5, 150, 105, 0.08)`, text `#059669`, border 1px solid `rgba(5, 150, 105, 0.2)`.

### Cards & Knowledge Blocks
- **Card Surface:** Background `#FFFFFF`, border 1px solid `#E2E8F0`, corner radius `0.5rem` (`rounded-lg`), padding `space-md`.
- **Card Header:** Title in `headline-sm` with trailing metadata chips or citation indicators. Divider hairline `1px solid #F1F5F9`.

### Selection Controls
- **Checkboxes & Radios:** 16px square or circular hit target with 1px border `#CBD5E1`. Checked state: background `#4338CA`, border `#4338CA`, icon white checkmark or center dot. Focus ring: `rgba(67, 56, 202, 0.2)`.

### Lists & Hierarchical Outlines
- **Tree Views:** Indentation line indicator 1px solid `#E2E8F0` at 16px steps. Hover state over list items: `#F8FAFC`. Active/Selected item: background `rgba(67, 56, 202, 0.06)`, text `#4338CA`, font weight `500`.

### Graph Nodes & Metadata HUD
- **Canvas Node Card:** Compact surface (`#FFFFFF`), border 1px solid `#E2E8F0`, left indicator stripe (2px width) tinted to the node's semantic entity accent. Top row provides the semantic badge; bottom row displays extraction confidence and citation count.