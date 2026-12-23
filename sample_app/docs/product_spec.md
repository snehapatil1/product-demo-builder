# Tasklane Product Specification

## Overview

Tasklane is a lightweight web-based task tracker for small teams. It keeps every project and every task in one place, so teams stop chasing updates across spreadsheets, chat threads and email. Tasklane runs in any modern browser and needs no installation.

## The problem

Small teams often track work in shared spreadsheets or long chat threads. Status gets lost, nobody is sure who owns a task, and managers spend time in status meetings just to learn what is done. As the number of projects grows, it becomes hard to see which projects are on track and which are falling behind.

## Who it is for

- **Team members** who need a simple list of what to work on next.
- **Project owners** who need to add work, assign it and see progress.
- **Managers and executives** who want a quick view of progress across all projects without asking for a status report.

## Core features

### Secure sign-in
Each person signs in with their work email and password. Passwords are always hidden on screen as they are typed.

### Projects list
After signing in, users see every project as a card. Each card shows the project name, a short description, the project owner and a progress bar with the number of tasks done out of the total.

### Project page
Opening a project shows its description, owner and overall progress, followed by the full task list. Each task shows its name, assignee, due date and status (Open or Done). Open tasks are listed first so the remaining work is always at the top.

### Add a task
On any project page, a user types a task name, picks an assignee and clicks **Add task**. The new task appears in the task list immediately, with the status Open.

### Mark a task as done
Every open task has a **Mark done** button. One click changes the task status to Done, and the project progress bar updates straight away.

### Dashboard
The Dashboard shows the number of projects, total tasks, open tasks, completed tasks and the overall completion rate. A table below lists every project with its owner, open and done task counts, and a progress bar.

## Benefits

- **One source of truth:** every task, owner and due date lives in one place.
- **Less time in status meetings:** progress is visible to everyone at any moment.
- **Clear ownership:** every task has a named assignee.
- **Fast to learn:** the core workflow is sign in, open a project, add a task and mark it done.

## Out of scope

Tasklane does not include time tracking, file attachments, comments or a mobile app. These may be considered for future releases.
