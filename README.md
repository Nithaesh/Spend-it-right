# Team kit (all data is FAKE)

    pip install -r requirements.txt
    python make_mock_data.py
    python run_all.py
    streamlit run app.py

| Person | Your file | You write | Scoreboard |
| --- | --- | --- | --- |
| A | a_trend.py | outputs/trend.json | python a_trend.py |
| B | b_intel.py | outputs/intel.json | python b_intel.py |
| C | c_audit.py | outputs/audit.json and the language model | python c_audit.py |
| D | d_planner.py, app.py | outputs/plan.json | python d_planner.py |

## Input contract (the real data must look like this)

- data/creators.csv: creator_id (c000, c001 ...), followers, unseen (0 or 1)
- data/posts.csv: post_id, creator_id, published_at (YYYY-MM-DD), caption, result (whole number)
- data/topics.json: {topic: [keywords]}
- data/brief.json: brand, goal, topics, avoid, budget

## Rules

- Do not change a field name without telling all three teammates.
- If a teammate's output is missing, the file in sample_outputs/ is used.
- Run python check.py before merging.
- When real data arrives, replace data/ and set COLLECTED in common.py.

## Not built yet

Real models, language model calls, brief parsing, chat, what-would-change, the live tamper
button, unseen-creator tests, bootstrap intervals, the planner baselines and the 50+ real topics
(the fake data has only 12).
