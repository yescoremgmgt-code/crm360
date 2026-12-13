# CoreTeam 360 — Acceptance test list (v1.0.0)

Work through this list once, with two browsers open:
- **A**: the boss, in a normal window.
- **B**: an employee, for example Hitesh, in a private/incognito window.

Tick each line when the result matches.

## Accounts & access

1. [ ] **Separate logins.** Boss logs in at A and lands on the Admin Dashboard. Hitesh logs in at B and lands on *My Dashboard*. Wrong passwords are refused. After several wrong tries the login is locked for a while.
2. [ ] **No access across roles.** At B, open `/admin/dashboard` in the address bar. You are sent back to the employee portal.
3. [ ] **Employee management.** At A, open **Employees**. Add a test employee and copy the temporary password. Log in with it: you are forced to set a new password. Deactivate the test employee: their login stops working.
4. [ ] **Team pages.** The Admin Dashboard shows a card for each of the 6 team members. The figures on each card match that person's real tasks.

## Tasks

5. [ ] **Create & assign.** At A, create a task for Hitesh with a priority, a due date, 2 milestones and a file. It shows up at B within a few seconds, without refreshing the page.
6. [ ] **Employees see only their tasks.** At B, only tasks assigned to Hitesh are listed. Opening another task's URL (`/employee/tasks/<other id>`) shows "not found".
7. [ ] **Progress & milestones.** At B, tick one milestone. Progress goes to 50%, and both A and B show it.
8. [ ] **Result achieved.** At B, fill in the achieved result. A sees expected vs achieved side by side.
9. [ ] **Attachments.** Upload a PDF: it works. Rename a `.exe` to `.pdf` and upload it: it is refused. Upload a file over 15 MB: it is refused.
10. [ ] **Overdue.** A task whose due date has passed shows as *Overdue* on both dashboards, using Indian time.
11. [ ] **Calendar.** **Calendar** shows the task on its due date.

## Review & approval

12. [ ] **Submit for review.** At B, click *Submit for review*. The task appears in **Pending Approvals** at A, with a notification.
13. [ ] **Decisions.** At A, click *Request revision* with a note. B is notified and can resubmit. Then *Approve* it: the task becomes Completed. The review history shows every step.

## Conversations & notifications

14. [ ] **Live chat.** Send messages both ways on the task. Each one appears instantly on the other side. Read ticks update. A reply quotes the original message.
15. [ ] **Edit/delete trail.** Edit a message and delete another. Both show as *edited* / *deleted*. At A, *Edit history* on the message still shows the original text.
16. [ ] **Notifications & announcements.** The bell count goes up for new assignments, messages and reviews. Clicking a notification opens the right task. An announcement from A appears at B.

## Boss views & reports

17. [ ] **Command Center.** **Command Center** shows the live workload, overdue items, items awaiting review and the per-person figures. Every number matches the task list.
18. [ ] **Reports & export.** **Reports** with a date range shows the charts. *Export Excel* opens in Excel with all the sheets. *Export CSV* opens with correct Hindi/English text.

## Settings, security & operations

19. [ ] **Settings.**
    - At A, add a department and rename it.
    - Switch to dark mode, reload the page and check that it stays dark.
    - In *Signed-in devices*, sign out the other browser: B is logged out immediately.
    - **System** shows real database and file sizes.
20. [ ] **Backup & restore.**
    - Click **Back up now**: a new backup appears in the list.
    - Run `scripts\restore.ps1` on a spare copy or another PC. The data comes back.
    - After `install-autostart.ps1`, stop the backend window. Within 10 minutes it is running again.

## Online access

- [ ] `https://yescore.dpdns.org` opens from a phone on mobile data.
- [ ] Logging in works there.
- [ ] Live chat works there: the task chat header shows *Live*, not *Auto-refresh*.

When every line is ticked, CoreTeam 360 v1.0.0 is accepted.
