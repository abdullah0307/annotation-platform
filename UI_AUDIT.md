# UI audit: Annotation Platform

**Date:** 2026-12-30 · **Standard:** WCAG 2.1 AA · **Format:** design critique + accessibility review

## Scope and method

- **Screens:** sign-in, projects list, project detail, users (including the edit panel), audit log, roles and access, my profile. Viewed as the administrator and as an annotator.
- **Widths and colour schemes:** desktop (1280 px) and phone (375 px), light and dark.
- **How it was checked:** a seeded copy of the same app with test people, projects and files, because the live server's admin password was not available. Contrast, labels, overflow and target sizes were measured in the browser. Screenshots were reviewed by eye.
- **Not tested:** screen readers (NVDA, VoiceOver), 200% zoom, the full keyboard path through every form, and loading and empty states.

## Design critique

### Overall impression

The app works and its structure is sensible. Navigation changes by role, cards are consistent, and validation messages are written in plain language. But it still looks like a prototype. Browser-default links and unlabelled form fields show through, every screen is a stack of cards, and the forms outrank the content people came for. The biggest opportunity is hierarchy: put the list first and move the forms into panels.

### Usability

| Finding | Severity | Recommendation |
|---|---|---|
| The "New project" and "Create user" forms sit above the list, so the list starts below the fold | 🔴 Critical | Put the list first. Open the form from a "New project" or "Add user" button, in a dialog or side panel |
| Clicking Edit on a user opens the form at the bottom of the page, after the whole table | 🔴 Critical | Open the form in place (expand the row) or in a side panel |
| "Add a member" defaults to the role "Project manager", so one careless click grants manager rights | 🔴 Critical | Default to Annotator, or require an explicit choice |
| The project page is one 1,753 px scroll: edit form, members, add member, classes and files all stacked | 🟡 Moderate | Split into tabs: Overview, Members, Data, Classes |
| Annotators get a file list with Download buttons and no next step. Nothing explains that annotation is not built yet | 🟡 Moderate | Show an explicit "Annotation tools coming soon" state |
| The Roles page shows permission IDs (`data.annotate`, `project.manage`) and ✓ / — markers | 🟡 Moderate | Plain sentences ("Can annotate", "Can approve") and "Yes" / "No" text |
| The audit log shows raw JSON in the Details column, and the date wraps to four lines | 🟡 Moderate | Readable sentences ("Archived project 'Old liver study'"), a fixed-width time column, pagination |
| The admin profile says "credentials not verified" | 🟢 Minor | Show credential status only for clinical profiles |
| On phones the header takes 133 px of an 812 px screen | 🟢 Minor | Collapse the navigation into a menu button below 640 px |
| On phones project names wrap to three lines in the table | 🟢 Minor | Use a card layout for lists below 640 px |

### Visual hierarchy

- **What draws the eye first:** the bright blue primary buttons ("Create project", "Create user") and the create forms. The eye lands on the wrong things first. In dark mode the buttons are the strongest element on every screen.
- **Reading flow:** top to bottom through stacked cards. There are no tabs or side navigation, so long pages have no anchors.
- **Emphasis:** page titles (22 px) and section titles (17 px) are close in size to body text (15 px). Status badges and role labels compete with names in the tables.

### Consistency

| Element | Issue | Recommendation |
|---|---|---|
| Links | Only the top navigation is styled. Other links fall back to browser blue (`#0000EE`), which is invisible on the dark card | One link colour rule per theme |
| Primary buttons | The same blue in both themes. White text on the dark-mode blue fails contrast | A separate dark-mode accent, or dark text on it |
| Class chips | Class colours are used as the text colour. Purple and red are hard to read on the dark background | Use the colour as a dot or fill, with neutral text |
| Type scale | Sizes of 13, 15, 17 and 22 px with little difference between levels | 16 px base, 14 px secondary, 20 / 24 / 28 px headings |
| Button sizes | Edit, Download and Remove use 13 px text in small outlined buttons | One button scale, at least 36 px tall, with primary, secondary and danger styles |
| Page titles | "Annotation Platform" in the browser tab on every page | Name the page, for example "Projects · Annotation Platform" |
| Actions | Text only, so Remove looks like Edit | Icons, or a clear colour for destructive actions |

## Accessibility (WCAG 2.1 AA)

**Issues found: 9** · Critical: 2 · Major: 3 · Minor: 4

| # | Issue | WCAG | Severity | Recommendation |
|---|---|---|---|---|
| 1 | Dark-mode primary buttons are 3.23:1 (Sign in, Create project, Create user, Save project, Save details) | 1.4.3 Contrast | 🟡 Major | Darker blue or dark text in dark mode. Target 4.5:1 |
| 2 | Dark-mode links are 1.75:1 (project names) and 1.97:1 (← All projects) | 1.4.3 Contrast | 🔴 Critical | Set link colours per theme |
| 3 | Class chips: dark mode Atelectasis 2.89:1 and Pneumonia 3.41:1. Light mode Effusion 3.19:1 and Normal 3.30:1 | 1.4.3 Contrast | 🟡 Major | Colour dot with neutral text |
| 4 | Tables spill out of their cards on phones: audit 1,182 px in a 351 px card, users 508 px, project files 409 px | 1.4.10 Reflow (layout breaks) | 🟡 Major | Scroll inside the card, or use a card layout |
| 5 | "← All projects" is 18 px tall and the brand link is 22 px | 2.5.8 Target Size (AA in WCAG 2.2, 24 px minimum) | 🟢 Minor | Hit areas of at least 24 px |
| 6 | Focus is visible: the browser's default focus ring is shown | 2.4.7 Focus Visible | ✅ Pass | Keep the outline. Do not remove it |
| 7 | Form fields have no programmatic labels: 9 controls on project detail, 10 of 14 on Users, 7 of 7 on Profile, including the current and new password fields. Screen readers announce them without names | 1.3.1, 3.3.2, 4.1.2 | 🔴 Critical | Add an `id` to each input and a matching `for` on its label |
| 8 | Every page has the same browser title | 2.4.2 Page Titled | 🟢 Minor | Set the title per route |
| 9 | The roles matrix uses ✓ and — with no text alternative | 1.1.1, 4.1.2 | 🟢 Minor | Use "Yes" and "No" text |
| 10 | The projects list has no heading. The project page heading includes the status word "active" | 1.3.1 | 🟢 Minor | Add a heading for each list. Keep the status separate |

### Colour contrast check

| Element | Foreground | Background | Ratio | Required | Pass? |
|---|---|---|---|---|---|
| Primary buttons, dark mode | `#ffffff` | `#5b8def` | 3.23:1 | 4.5:1 | ❌ |
| Project name links, dark mode | `#0000ee` | `#172029` | 1.75:1 | 4.5:1 | ❌ |
| ← All projects, dark mode | `#0000ee` | `#0f141b` | 1.97:1 | 4.5:1 | ❌ |
| Atelectasis chip, dark mode | `#7c3aed` | `#172029` | 2.89:1 | 4.5:1 | ❌ |
| Pneumonia chip, dark mode | `#dc2626` | `#172029` | 3.41:1 | 4.5:1 | ❌ |
| Effusion chip, light mode | `#d97706` | `#ffffff` | 3.19:1 | 4.5:1 | ❌ |
| Normal chip, light mode | `#16a34a` | `#ffffff` | 3.30:1 | 4.5:1 | ❌ |
| Primary button, light mode | `#ffffff` | `#2563eb` | 5.17:1 (calculated) | 4.5:1 | ✅ |

### Keyboard

- Focus is visible. Pressing Tab three times from the top of the projects screen moved focus into a form field, and the focus ring was clearly visible.
- Full keyboard paths through every form and the edit panels were not tested.

### Screen reader

- Not tested with a real screen reader. The label issue in finding 7 means form fields would be read without names.

## What works well

- Navigation depends on role: annotators see only their own projects and no admin links.
- Rule messages explain the reason in plain language. For example: "Only doctors with verified credentials can be clinical reviewers."
- Status is shown in words as well as colour: "verified", "active", "must change password".
- Focus rings are visible, the sign-in form is fully labelled, and the page language is set.
- Light mode mostly passes contrast. The only failures are the class chips.
- On desktop, most screens fit without sideways scrolling. The audit log is the exception.

## Priority recommendations

1. **Fix labels and colours first.** Associate every label with its field and set link and button colours for each theme. These are small code changes with the biggest accessibility gain.
2. **Put lists first.** Move "New project", "Create user" and the edit forms into dialogs or side panels. Split the project page into tabs.
3. **Make it work on phones.** Use card rows for tables, collapse the header into a menu, and write the audit log as readable sentences.
4. **Use plain language and a safe default.** Describe permissions in words, and default "Add a member" to Annotator.
5. **Build a visual system.** Adopt a type scale and a button scale, use one accent per theme, add icons for actions, and set a title per page.
