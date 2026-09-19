# ImBesideYou Assignment - Task Mining and Automation Proposal

Recover business processes from raw desktop operation logs,
identify automation candidates, and build a working prototype.

## Author
Meet Moondra,
IIT Guwahati - School of Interdisciplinary Studies and Sustainability,
M.Tech Robotics and AI Engineering,
meet.moondra@iitg.ac.in

## Setup
1. `python3 -m venv venv && source venv/bin/activate`
2. `pip install -r requirements.txt`
3. Put dataset_a/ and dataset_b/ under task-mining-data/AI_Engineer/ (not tracked in git). Only needed to re-run Steps 1 and 2.

The engine uses installed Edge, then Chrome as seen in the dataset. If neither is found it prints the
install command for Playwright's bundled Chromium and exits.

## Run the automation prototype
The real portals aren't reachable, so this runs against a local mock. In one terminal:

    python3 scripts/automation/mock_portal_server.py

In a second terminal:

    python3 scripts/automation/automation_engine.py --process all

Output goes to docs/automation_logs/.

## Structure
- segments.jsonl - Step 1 output (Dataset B)
- scripts/pipeline/ - Steps 1 and 2 (each script's docstring has its command)
- scripts/checks/ - one-off investigations
- scripts/automation/ - Step 3: mock portal and automation engine
- docs/analysis/ - Step 2 outputs
- docs/automation_logs/ - automation run logs and summary
- docs/WORKLOG.md - daily progress log
<<<<<<< HEAD
- Report_ImbesideYou_MeetMoondra.pdf - final report
=======
>>>>>>> 66f300e237fcc420f7a5c8aa2e2b7af4e98f492d
