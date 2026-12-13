# Employees assigning tasks to each other (v2.2)

The Boss decides, person by person, who may assign tasks to whom. By default nobody can: employees only add tasks for themselves, as before.

## Boss: give or change permission

There are two places to do it:
- **Employee Management**: click the person icon on an employee's row, "Who can they assign tasks to?".
- **Settings → Task assignment permissions**: shows everyone who has permission. Click **Change**, or **Show all employees** to give someone new permission.

Choose one of three options:

| Option | Meaning |
|---|---|
| Nobody (default) | Own tasks only |
| Selected people and departments | Only the people you tick and the departments you choose. A department includes people who join it later. |
| Everyone | Any active employee. Use this only for senior people, such as the GM. |

- **Permission is one-way.** If Satish can assign to Hitesh, Hitesh still can't assign to Satish unless you allow it separately.
- **Nobody can assign a task to the Boss.**
- **The employee is notified** when their permission is given or removed.
- **Every change is kept in the Activity Logs** (Accounts), with the old and new setting, for example "Satish: Sales dept → Sales dept, Hitesh".
- **If you remove the permission**, tasks they already assigned stay as they are, with them as the first approver. They just can't assign new ones.

## Employee with permission

- **My Tasks → Assign a task** (or **Assigned by me** in the menu) opens the usual task form.
  - The list of people shows only who the Boss allowed, plus yourself. Milestones can go only to the people on the task.
- **Assigned by me** lists the tasks you gave out, with who has them, the status and the progress.
- **While the work isn't submitted yet**, you can edit the task: title, details, **priority, due date**, milestones and the people on it (within your permission). You can also **cancel** it.
- **You can't delete or archive tasks**, and you can't change the department. Only the Boss can.
- **You follow the task conversation**, and you're notified when the status changes.

The person receiving the task gets the usual "New task" phone notification, and the task shows **"From Satish"**.

## The Boss is notified every time

- "**Satish assigned T-0142 to Hitesh**", with the title, priority and due date.
- When they add someone to an existing task.
- When they edit or cancel a task.

**All Tasks → More → Added by → Assigned by employees** lists all of these tasks.

## Two-step approval

1. The person doing the work clicks **Submit for review**.
2. **Step 1: the person who assigned it** gets "submitted for your approval". It appears under **To approve** in their menu, and on the task page.
   - **Approve → send to Boss**: the task stays *Under Review* and moves to the Boss.
   - **Request revision** or **Reject**: it goes back to the person doing the work with the reason. The Boss is informed.
3. **Step 2: the Boss** gets "Satish approved T-0142 — needs your final approval". It appears in **Pending Approvals**, marked *Step 2 of 2*. Only after the Boss approves is the task **Completed**.

Other rules:
- While a task waits at step 1, the Boss sees it as *Step 1 of 2 — waiting for Satish*. The Boss can still request a revision or reject it at any time. The Boss can also **Approve now (skip step 1)**, and the review history records that this was done.
- The database itself refuses to complete a task that is still waiting for step 1 without that override.
- If the assigner did the work themselves, or their account is deactivated, the submission goes straight to the Boss.
- The review history on the task shows both steps: who approved, when, and their comments.

## The Boss's own tasks (v2.4.1)

The Boss can add tasks for himself, as his own to-do list, or join a task alongside employees.

- **Where to find them:** **My Tasks** in the Boss menu lists them. **New task** there is already set to *Himanshu Chopra (me)*. In any task form, you're at the top of the people list as **(me)**.
- **Voice:** "Speak a task" with no name, or with "mujhe" or "myself", becomes your own task.
- **Claude:** "Create a task for me: …" works too.
- **Privacy:** a task that's only yours is visible only to you. Employees never see it.
- **No approval needed:** mark it **Completed** yourself. If employees are on the task with you, they submit their work as usual and you approve it.
- **Employees still can't assign tasks to the Boss,** whatever their permission.
- **Team reports and performance scores** only count employees, so your own tasks don't change anyone's numbers.

## Update steps (v2.2)

```
cd /d D:\yes\coreteam360-phase1\coreteam360
powershell -ExecutionPolicy Bypass -File scripts\stop-coreteam.ps1
powershell -ExecutionPolicy Bypass -File scripts\backup.ps1
xcopy /E /Y "%USERPROFILE%\Downloads\coreteam360-v2.2\coreteam360\*" "D:\yes\coreteam360-phase1\coreteam360\"
cd backend
python -m alembic upgrade head
cd ..\frontend
npm run build
cd ..
powershell -ExecutionPolicy Bypass -File scripts\start-coreteam.ps1
```

Employees who are already logged in see the new menu items after they refresh the page, or close and reopen the app.

### Quick test
1. As the Boss, open **Settings → Task assignment permissions → Show all employees**. Give **Satish** the option *Selected*, and tick **Hitesh**. Save.
2. Log in as Satish. **Assigned by me → Assign a task**: only Hitesh and Satish are listed. Create a task with a due date. The Boss gets "Satish assigned T-… to Hitesh".
3. As Satish, change the priority and due date. The Boss and Hitesh are notified.
4. As Hitesh, start the task and **Submit for review**. Satish gets the notification. Open **To approve** and click **Approve → send to Boss**. The task is still *Under Review*.
5. As the Boss, open **Pending Approvals**. The task shows *Step 2 of 2 · Satish approved*. Approve it, and it becomes **Completed**.
