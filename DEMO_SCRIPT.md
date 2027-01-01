# Two-Minute Demo Script

Use the real app. Do not use prepared numbers; read them from the screen.
Before recording: start the backend on port 8000 and the frontend on port 3000.

| Time | Screen | Action | Line |
| --- | --- | --- | --- |
| 0:00–0:12 | `/` | Load the landing page. Do not scroll far. | "Spend It Right turns a campaign brief into a checked creator plan." |
| 0:12–0:25 | `/` | Move the budget slider once. | "The Money Bar shows how spend splits across creators." |
| 0:25–0:45 | `/plan` | Show the idle state. Point at brief, budget, and the three agent switches. Press **Plan campaign**. | "The brief is a daily sunscreen brand with ten lakh rupees. The planner checks trends, view estimates and audit risk." |
| 0:45–0:58 | `/plan` | Wait for the plan. Read the money bar, spent amount, and likely range. | "This is the mix the planner chose and the likely range." |
| 0:58–1:12 | `/plan` | Open one chosen creator row. Read the per-post range and the total likely views. | "Each creator shows the estimate per post and the total across posts, so the numbers agree." |
| 1:12–1:28 | `/plan` | Scroll to **Left out** and **Disagreements**. | "Rejected creators have a checked reason. Disagreements show which agent won and why." |
| 1:28–1:40 | `/plan` | Open **Ask about this plan**. Ask: "What happens if we cut the budget to 600000?" | "The answer re-runs the planner and keeps the current brief." |
| 1:40–1:52 | `/plan` | Click **Set the budget to ₹6,00,000** and press **Plan campaign** if needed. | "The custom brief is unchanged; only the budget changed." |
| 1:52–2:00 | `/stress-test` | Show a planted fault result if it is already loaded. Otherwise open `/analytics` and stop on the planner table. | "A planted fault removes the creator. The analytics page shows the backtest against both baselines." |

## Recorded version

`DEMO.mp4` is a 53-second silent walkthrough made from live screenshots of the
app, with a caption bar for each step (`scripts/record_demo.mjs`). It covers:
landing and Money Bar, plan generation, creator rows, the budget question in
Ask, and the analytics page. It does not cover the stress-test page.

## Recording notes

- The plan run takes about 3–10 seconds; cut the wait in editing.
- Say only numbers that are visible on the screen.
- Do not claim that the trend agent changes the ₹10L plan. If asked, it changes
  the scores and the plan at smaller budgets.
