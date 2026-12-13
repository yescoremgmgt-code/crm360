# Speak a task (v2.3, AI from v2.4)

Anyone can add a task by saying it, in English, Hindi or Hinglish, instead of typing it.

**Privacy:** names, dates and priority are understood **on your own system**. From v2.4, an optional AI (Groq) also writes the title and description; only the spoken sentence is sent to it (see below). The phone's own voice typing in Chrome turns speech into text, the same as the mic buttons already in the app.

## How to use it

1. Open **My Tasks** (or **All Tasks** for the Boss) and tap **🎙 Speak a task**.
2. Choose **English / Hinglish** or **हिन्दी**, tap the mic, and say the task.
3. The words appear in a box. You can correct them by typing.
4. Tap **Make the task**. The usual task form opens, already filled in, with a purple note showing what was understood.
5. Check it, fix anything, and tap **Create**. **Nothing is saved before this.**

## What it understands

| You say | It fills in |
|---|---|
| "Rahul ko …", "for Hitesh", "सतीश को …", "Lallan ji ko" | **Who it's for.** Names also match from Hindi script and spelling variations (Satish / Sathish / सतीश). |
| "mujhe", "myself", "मुझे" (or no name, for an employee) | Yourself |
| "aaj", "kal", "parso", "3 din mein", "Friday tak", "agle Somvar", "next week", "20 tareekh", "15 December", "18/11", "month end" | **Due date**, worked out in India time |
| "urgent", "jaldi", "zaroori" → High · "bahut urgent", "turant", "asap" → Critical · "aaram se", "no hurry" → Low | **Priority** (Medium if nothing is said) |
| "pehle … phir … uske baad …", "first … then … finally …" | **Milestones**, one per step |
| "shaam 6 baje", "evening" | Added to the description (tasks have a date, not a time) |
| Everything else | **Title**, with filler words like "task banao", "karna hai" and "please" removed. The full sentence is kept in the description. |

**Examples:**
- *"Rahul ko kal tak Dr Mehta ki file cover design bhejni hai, urgent hai. Pehle client se colour confirm karna, phir final design bhejna."*
  → For Rahul · due tomorrow · High · 2 milestones
- *"Satish ko Friday tak 15 purane clients ko follow-up call karni hai"* → For Satish · due Friday
- *"हितेश को 15 दिसंबर तक व्हाट्सएप API सेटअप करना है"* → For Hitesh · due 15 Dec

## AI title and description (v2.4, Groq, free)

Without AI, the title is what was said minus filler words, for example "Dr Mehta ki file cover design bhejni". With AI it becomes:

- **Title:** Send file cover design to Dr Mehta
- **Description:** Confirm the colour with the client first, then send the final file cover design to Dr Mehta.
- **Milestones:** Confirm colours with the client → Send the final design

**How the work is split:**
- **The AI only writes the wording** (title, description, milestone steps).
- **Who it's for, the due date and the priority** still come from the exact built-in understanding, so the AI can't change them.
- **The AI is told** never to change or invent names, client names, numbers, amounts or dates.
- **The server double-checks every number:** if the AI's text contains a number that wasn't said, its version is thrown away and the built-in version is used.
- **The person still checks everything** before saving. The purple note says "Title and description written by AI", and the original sentence is kept at the end of the description.

**Fallback:** if the AI is slow (over 20 seconds), unreachable, out of its free limit, or switched off, the built-in version is used automatically. There's also a **Skip AI** button while it's working.

**Privacy:**
- Only the spoken sentence is sent to Groq. No names list, task list or other CRM data is sent.
- The key stays in `backend\.env` on the office PC and never goes to phones.

**Limit:** 60 AI tidy-ups per person per day, to stay well inside Groq's free limits.

### One-time setup (about 5 minutes, free, no card)
1. On the office PC, go to **https://console.groq.com** and sign in. A Google account works.
2. Open **API Keys → Create API Key**. Name it `CoreTeam 360` and copy the key, which starts with `gsk_`. It's shown only once.
3. Open `D:\yes\coreteam360-phase1\coreteam360\backend\.env` in Notepad and add this line at the end:
   ```
   GROQ_API_KEY=gsk_your_key_here
   ```
4. Restart CoreTeam 360:
   ```
   powershell -ExecutionPolicy Bypass -File scripts\stop-coreteam.ps1
   powershell -ExecutionPolicy Bypass -File scripts\start-coreteam.ps1
   ```
5. In CoreTeam 360, open **Settings → Speak a task**:
   - It should show **AI … Working**.
   - Click **Test AI**. You'll see the title, description and steps it made, and how long it took.
   - Choose **English (recommended)** or **Same as spoken** for the language.

**Keep the key private.** Never share it on WhatsApp. If it ever leaks, delete it in the Groq console and create a new one.

**Model:** `openai/gpt-oss-20b` (the default). To try another Groq model, add `GROQ_MODEL=…` to `.env` and restart.


- **Permissions don't change.** Employees can only give tasks to themselves and the people the Boss allowed (Settings → Task assignment permissions). If they name someone else, the form warns them, and the task can't go to that person.
- **If a name matches two people,** for example two Aditis, the form asks which one.
- **The two-step approval and Boss notifications** work exactly as for typed tasks.
- **Voice tasks are marked `source: voice`** in the Activity Logs (Task created).
- **The Boss can switch it off** for everyone in **Settings → Speak a task**. Typing tasks always works.

## Limits

- **Names, dates and priority use the built-in understander,** so clear sentences work best: who + what + by when + how urgent. The AI improves the wording, not these fields.
- **Voice typing needs Chrome** (Android or computer) or Safari (iPhone), and an internet connection. Without a microphone, type the sentence in the box and tap Make the task.

## Update steps (v2.4)

```
cd /d D:\yes\coreteam360-phase1\coreteam360
powershell -ExecutionPolicy Bypass -File scripts\stop-coreteam.ps1
xcopy /E /Y "%USERPROFILE%\Downloads\coreteam360-v2.4\coreteam360\*" "D:\yes\coreteam360-phase1\coreteam360\"
cd frontend
npm run build
cd ..
powershell -ExecutionPolicy Bypass -File scripts\start-coreteam.ps1
```

This update has no database change. After updating, do the one-time AI setup above.
