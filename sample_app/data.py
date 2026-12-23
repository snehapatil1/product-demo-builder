"""Realistic sample data for the Tasklane demo app: 4 projects and 20 tasks.

The app keeps data in memory, so restarting it (or opening /reset) restores this exact data.
That keeps every demo recording repeatable.
"""

TEAM = ["Priya Shah", "Marcus Lee", "Elena Torres", "Sam Okafor", "Jordan Kim"]

PROJECTS = [
    {
        "id": 1,
        "name": "Website Redesign",
        "description": "Refresh the marketing site with a cleaner layout and faster pages.",
        "owner": "Priya Shah",
    },
    {
        "id": 2,
        "name": "Mobile Onboarding",
        "description": "Shorten the first-run flow so new users reach value in their first session.",
        "owner": "Marcus Lee",
    },
    {
        "id": 3,
        "name": "Q1 Product Launch",
        "description": "Coordinate marketing, sales enablement and support for the Q1 release.",
        "owner": "Elena Torres",
    },
    {
        "id": 4,
        "name": "Customer Support Portal",
        "description": "Give customers one place to search help articles and track their requests.",
        "owner": "Sam Okafor",
    },
]

TASKS = [
    # Website Redesign
    {"id": 1, "project_id": 1, "title": "Audit current page speed", "assignee": "Jordan Kim", "due": "2026-11-06", "done": True},
    {"id": 2, "project_id": 1, "title": "Create homepage wireframes", "assignee": "Priya Shah", "due": "2026-11-13", "done": True},
    {"id": 3, "project_id": 1, "title": "Write new About page copy", "assignee": "Elena Torres", "due": "2026-11-20", "done": False},
    {"id": 4, "project_id": 1, "title": "Compress hero images", "assignee": "Jordan Kim", "due": "2026-11-24", "done": False},
    {"id": 5, "project_id": 1, "title": "Set up redirects for old URLs", "assignee": "Marcus Lee", "due": "2026-12-01", "done": False},
    # Mobile Onboarding
    {"id": 6, "project_id": 2, "title": "Map the current sign-up flow", "assignee": "Marcus Lee", "due": "2026-11-04", "done": True},
    {"id": 7, "project_id": 2, "title": "Interview five new users", "assignee": "Priya Shah", "due": "2026-11-10", "done": True},
    {"id": 8, "project_id": 2, "title": "Design welcome checklist screen", "assignee": "Priya Shah", "due": "2026-11-18", "done": True},
    {"id": 9, "project_id": 2, "title": "Add progress bar to setup steps", "assignee": "Jordan Kim", "due": "2026-11-25", "done": False},
    {"id": 10, "project_id": 2, "title": "Test onboarding on small screens", "assignee": "Sam Okafor", "due": "2026-12-02", "done": False},
    # Q1 Product Launch
    {"id": 11, "project_id": 3, "title": "Draft launch announcement", "assignee": "Elena Torres", "due": "2026-11-21", "done": False},
    {"id": 12, "project_id": 3, "title": "Record feature walkthrough video", "assignee": "Marcus Lee", "due": "2026-12-05", "done": False},
    {"id": 13, "project_id": 3, "title": "Update pricing page", "assignee": "Priya Shah", "due": "2026-12-09", "done": False},
    {"id": 14, "project_id": 3, "title": "Brief the sales team", "assignee": "Elena Torres", "due": "2026-12-12", "done": False},
    {"id": 15, "project_id": 3, "title": "Prepare support FAQ", "assignee": "Sam Okafor", "due": "2026-12-15", "done": False},
    # Customer Support Portal
    {"id": 16, "project_id": 4, "title": "Choose help center categories", "assignee": "Sam Okafor", "due": "2026-11-03", "done": True},
    {"id": 17, "project_id": 4, "title": "Migrate top 50 help articles", "assignee": "Jordan Kim", "due": "2026-11-14", "done": True},
    {"id": 18, "project_id": 4, "title": "Build request status page", "assignee": "Marcus Lee", "due": "2026-11-19", "done": True},
    {"id": 19, "project_id": 4, "title": "Add search to help center", "assignee": "Jordan Kim", "due": "2026-11-26", "done": False},
    {"id": 20, "project_id": 4, "title": "Collect beta feedback", "assignee": "Sam Okafor", "due": "2026-12-03", "done": False},
]
