# DemoPro User Guide

This guide shows you how to make a narrated demo video of your product with DemoPro. You don't need any technical knowledge. Read it once from top to bottom, then keep it open while you make your first demo.

**Contents**

1. [What DemoPro does](#what-demopro-does)
2. [Before you start](#before-you-start)
3. [The four screens at a glance](#the-four-screens-at-a-glance)
4. [Dashboard: find or start a demo](#dashboard-find-or-start-a-demo)
5. [Setup: describe your demo](#setup-describe-your-demo)
6. [Review: record, write, approve and build](#review-record-write-approve-and-build)
7. [Output: watch, download and keep versions](#output-watch-download-and-keep-versions)
8. [How to write good click steps](#how-to-write-good-click-steps)
9. [Choosing an audience and a length](#choosing-an-audience-and-a-length)
10. [Common messages and what to do](#common-messages-and-what-to-do)
11. [FAQ](#faq)
12. [Glossary](#glossary)

---

## What DemoPro does

Making a product demo video usually takes days. Someone plans the story, someone records the screen, someone writes and reads the narration, and someone edits it all together. Every time the product changes, the video goes out of date, and one video rarely suits every viewer.

DemoPro does most of that work for you. You give it three things: the clicks you want to show, your product's documents, and a short brief saying who the video is for. DemoPro then:

1. **Records your real product.** It opens your product in a web browser, performs each click, and records the screen. The video is always a real recording of your product. DemoPro never invents footage.
2. **Writes the narration from your documents.** The narration is written from the parts of your own product documents that match each step. An AI check then compares every line with those documents and flags any line it can't back up.
3. **Lets you review everything.** You read, edit and approve every line before anything is built.
4. **Builds the finished video.** It adds a voiceover, captions, and title and closing cards.

You can rewrite the same demo for a different audience in one click, and you can make a fresh version when the product changes.

DemoPro works only with **web-based products**, meaning anything that runs in a web browser. It can't record desktop or phone apps.

---

## Before you start

Gather these before you open DemoPro:

| You need | Why | Example |
|---|---|---|
| **The product's web address** | DemoPro opens this address to start recording. It must start with `http://` or `https://`. | `https://demo.yourproduct.com` |
| **The list of clicks to show** | Each click becomes one step in the video. For each step, also note what the screen should look like afterwards. See [How to write good click steps](#how-to-write-good-click-steps). | "Click the Projects tab" → "List of projects" |
| **Product documents** | The narration's facts come from these. Use PDF, Markdown (.md) or plain text (.txt) files, such as a feature guide, release notes or help pages. | `feature_guide.pdf` |
| **Who the demo is for** | DemoPro adjusts the wording for an executive, technical, new-user or investor audience. | "New users on our team" |
| **How long it should be** | Choose a 60-second social clip, a 3-minute website video, or a full walkthrough with no time limit. | "Website, 3 minutes" |

**About logins.** If your product needs a sign-in, you never type the username or password into DemoPro. Whoever installed DemoPro sets up one demo login once. To sign in during recording, add sign-in steps such as "Type the demo email into the Email field" and "Type the demo password into the Password field". DemoPro fills in the stored login when it performs them (see [How to write good click steps](#how-to-write-good-click-steps)).

**Use a demo or test version of your product.** DemoPro really clicks the buttons, so anything your steps do (adding a task, changing a setting) really happens in the product. Don't point it at live customer data.

**Make sure the product is running.** DemoPro can only record a product it can reach

---

## The four screens at a glance

The menu on the left of every screen has four items. You normally work through them in order:

| Screen | What you do there |
|---|---|
| **Dashboard** | See all your demos and start a new one. |
| **Setup** | Enter the product address, the click steps, the documents and the brief. |
| **Review** | Record the product, write the narration, edit and approve it, and build the video. |
| **Output** | Watch and download the video, and save or create versions. |

The **Current project** box under the menu shows which demo you're working on.

---

## Dashboard: find or start a demo

![The Dashboard: Your Demo Studio](ui-screenshots/dashboard.png)

The Dashboard, titled **Your Demo Studio**, is the home screen. Use it to start a new demo or reopen an earlier one.

**To start a new demo:**

1. Click **Create a Demo** (or **New project** above the project list).
2. The Setup screen opens with a blank draft.

**To reopen a demo:**

1. Scroll to **Your Projects**.
2. Type part of its name in **Search projects** if the list is long.
3. Click **Open** on its row. The demo opens on the Setup screen.

The **Status** column shows how far each demo has got:

| Status | Meaning |
|---|---|
| Setup on file | The setup is saved. Nothing has been recorded or written yet. |
| Script in review | A script exists, but not every line is approved yet. |
| Script approved | Every line is approved. You can build the video. |
| Video file present | A finished video exists. Go to Output to watch it. |
| Project folder only / Script status unknown / Status unavailable | Something is incomplete or unreadable. Try opening the demo in Setup and saving it again. If Setup says "This project could not be opened", ask whoever installed DemoPro, or start a new demo. |

The four cards under **How DemoPro Works** are shortcuts to the screens.

---

## Setup: describe your demo

![The Setup screen: Create Your Demo](ui-screenshots/setup.png)

The Setup screen, titled **Create Your Demo**, has four numbered sections on the left. The **Project Readiness** panel on the right shows which sections are finished. Nothing is stored until you click **Save project**.

**Choosing which demo to edit.** At the top, **Open existing project** shows the demo you're editing. "New draft (not yet saved)" means a brand-new demo. Pick another demo from this list to switch to it. Click **New Project** to start a blank one. If you have unsaved changes, DemoPro asks first: click **Discard changes and switch** to leave without saving, or **Keep editing** to stay.

### 1 Project Details

1. **Demo name**: a short name you'll recognise, such as "Task tracker onboarding". It also appears on the video's title card.
2. **Product URL**: the web address where the demo starts, including `http://` or `https://`. Never put a username or password in it.
3. **Login required**: tick this if the product needs a sign-in. It records that the product needs a login, but it doesn't sign in by itself: the sign-in happens through your sign-in steps (see [How to write good click steps](#how-to-write-good-click-steps)). The note next to it ("Login details are read from the .env file and are never entered here.") means the login comes from DemoPro's settings, which whoever installed DemoPro filled in.

### 2 Click Steps

![The Click Steps table with eight steps](screenshots/phase2-click-steps.png)

Each row is one step. It has two columns:

- **Instruction**: the one action to perform, for example "Click the Sign in button".
- **Expected screen**: what the screen should show after that action, for example "Projects list with four project cards". DemoPro checks the screen against this after every step, so describe what you would see.

Both columns are required for every row. See [How to write good click steps](#how-to-write-good-click-steps) for tips.

**To add steps one at a time:**

1. Click **Add step**. A new empty row appears.
2. Click the **Instruction** cell of the new row and type the action.
3. Click the **Expected screen** cell and describe the screen.

**To paste a whole list at once:**

1. Click **Paste numbered steps**.
2. In the **Numbered instructions** box, paste one step per line, each starting with a number and a full stop or bracket:

   ```
   1. Click the Projects tab
   2. Open the Website Redesign project
   ```

3. Click **Append numbered steps**. The steps are added below any existing ones.
4. Fill in the **Expected screen** column for each new row. Pasting only fills in the instructions.

**To reorder or delete steps:**

1. Choose the step in the selector next to **Add step** (it shows "Step 1", "Step 2" and so on).
2. Click **Move up**, **Move down** or **Delete step**.
3. If you deleted by mistake, click **Undo last step deletion**.

### 3 Supporting Documentation

1. Click **Upload** (or drag files onto the box). You can choose several PDF, Markdown or text files at once.
2. The chosen files are listed as "Selected, not yet added". Click **Add selected documents** to put them on the list. Click **Clear selected files** to start the selection again.
3. Each listed document shows its type, size and a status: **Queued upload** (added, not yet saved), **Saved document**, or **Queued replacement**.
4. To take a document off the list, click its **Remove** button. Until you save, you can bring it back with **Restore**.
5. To update a document with a newer copy that has the **same file name**, choose the new file with Upload, then click **Replace** on the listed document. Or open **Replace options** and tick **Replace listed documents with matching filenames** before clicking **Add selected documents**.

Use documents that contain real text. A scanned PDF that is just a picture of pages gives DemoPro nothing to read, and the Review screen will say "The documents have no readable text".

### 4 Demo Brief

1. **Audience**: Executive, Technical, New user or Investor. See [Choosing an audience and a length](#choosing-an-audience-and-a-length).
2. **Export preset**: Social — 60 seconds, Website — 3 minutes, or Full walkthrough.
3. **Tone**: a few words describing how the narration should be written, such as "clear and friendly" (the default) or "confident and simple".
   Tone changes the wording only. The voice itself comes from the voice service DemoPro uses and can't be changed.
4. **Demo goal**: one or two sentences on what viewers should understand or do after watching. For example: "Show how fast a team can set up and track work."

### Save

1. Check the **Project Readiness** panel. It shows "*N* of 4 sections ready". Each section is marked **Complete** or **Needs attention**, with a short note saying what's missing.
2. Click **Save project**.
3. A green message confirms it: "Project saved: demo_…". The text after the colon is the demo's ID. You'll see it in the project lists.

If something is missing, the panel shows "Save failed" and red notes appear next to the fields that need fixing. Your typing is kept. Fix the notes and save again.

**Changing a saved demo.** You can change anything and save again. If you change the steps, the web address or the Login required box after recording, a yellow note warns that some saved browser actions will be cleared. That's expected: record the product again on the Review screen afterwards. Changing the setup never rebuilds the recording or the video by itself.

### Delete Project

At the bottom of Setup, **Delete Project** removes a saved demo and everything in it: its setup, documents, recording, script and all versions. This can't be undone.

1. Tick **I understand that this permanently deletes the project and all its files**.
2. Click **Delete project**. You'll see "Project deleted: demo_…".

---

## Review: record, write, approve and build

![The Review & Build screen](ui-screenshots/review-project.png)

On the Review screen, titled **Review & Build**, you turn your setup into a finished video. Start by choosing your demo in the **Project** list at the top right.

### Step 1: Record the product

1. Make sure your product is running and reachable.
2. Leave **Replay saved actions** unticked for the first recording. (See [Re-recording](#re-recording) for when to tick it.)
3. Click **Record product**.
4. Wait. You'll see "Recording the product — this takes about a minute…". The browser runs in the background, so no window opens. Don't click anything else while it works.

DemoPro performs each step, takes a screenshot, and checks the screenshot against your **Expected screen**. If a step doesn't work, DemoPro tries a second time (with **Replay saved actions** ticked, it tries only once). If it still fails, recording stops at that step.

If the product isn't running or its address can't be reached, the screen may show a red error box instead of a message. Check that the product opens at the Product URL in your own browser, then click **Record product** again.

- **All steps worked:** "Recording finished: all 8 steps verified ok. Screenshots and the action log were saved."
- **A step failed:** "Recording stopped after 3 of 8 steps ok — …" followed by the reason. Go back to Setup, make that step's instruction or expected screen clearer, save, and record again. See [How to write good click steps](#how-to-write-good-click-steps).

Fix any failure before you go on. The script only covers the steps that recorded successfully.

### Step 2: Write the script

1. Click **Write script**.
2. Wait. You may first see "Preparing your documents..." while DemoPro reads your documents, then "Writing and checking the script — this can take a minute or two…".
3. When it's done: "Script written for New user. Segments not supported by the docs are marked; approve each segment when ready."

DemoPro writes one short piece of narration, called a **segment**, for each recorded step. It uses your step text, your brief, and the parts of your documents that match each step. Then an AI check compares each segment with those document parts. This check is a helpful guard, not a guarantee, so read every segment yourself.

**About your documents.** DemoPro prepares your documents for searching by itself. It does this the first time you write a script, and again whenever you've added, removed, renamed or changed a document in Setup, so the narration always uses your latest documents. If nothing changed, this step is skipped and "Preparing your documents..." only flashes. If the demo has no documents, you'll see "Add at least one document on the Setup screen before writing the script."

**Want a different audience?** Under **Refine for audience**, choose an **Audience** and click **Rewrite for this audience**. The whole script is rewritten, and every approval is cleared, so you'll need to approve again.

### Step 3: Review, edit and approve each segment

Under **2 Script & Scene Review**, each segment appears as a card. The first one is open. The others are listed below as "Segment 2 · Step 2" and so on. Click one to open it.

Each card shows:

- **Recorded step & screenshot**: the screenshot from the recording and the step's instruction.
- A badge: **Supported** (the documents back up this narration), **⚠ Not supported** (they don't, and the reason is shown), or **✓ Approved**.
- The time range, for example "0.0s – 4.1s of recording".
- **Narration**: the words the voice will say, with a word count.
- **Sources**: which documents the narration came from. If there are none, it says "No sources for this segment."

**To accept a segment as it is:** click **Approve**.

**To change the wording yourself:**

1. Edit the text in the **Narration** box.
2. Click **Save edit**. DemoPro saves your text and checks it against the documents again.
3. Read the result, then click **Approve**.

You must click **Save edit** before **Approve**. If you don't, DemoPro reminds you: "save and re-check your edit before approving".

**To have DemoPro reword it for you:**

1. Optionally, type what you want in **Rewrite request (optional)**, such as "make it shorter" or "focus on the benefit".
2. Click **Rewrite**.
3. Read the new text, then click **Approve**.

**About "Not supported" segments.** This means DemoPro couldn't find that claim in your documents. Either edit or rewrite the narration so it says only what the documents say, or add a document that covers it (in Setup). You can still approve the segment yourself, but check the claim first, because it will be spoken in your video.

**Shortcut:** in the **Build video** box, **Approve all supported** approves every segment marked Supported in one click. You still need to deal with any Not supported ones.

### Step 4: Build the video

The **Build video** box shows "*N* of *M* segments approved" and the **Script status**.

1. Approve every segment. **Build video** stays grey until you do.
2. Click **Build video**.
3. Wait. You'll see "Building the video…". DemoPro records the voiceover and puts the video together, which can take several minutes.
4. When it's done, a green message starts with "Video built:", followed by the video's file name and length in seconds.
5. Go to the **Output** screen to watch it.

The video uses the **Export preset** you chose in Setup. It has a title card with the demo name, audience and length, then the recording with the voiceover, then a closing card. Social and Website videos show captions on the video. Full walkthrough videos don't, but every preset comes with a captions file you can download on Output.

### Re-recording

- **After changing steps in Setup:** leave **Replay saved actions** unticked and click **Record product** again.
- **To repeat exactly the same clicks** (for example, after a small visual change to the product): tick **Replay saved actions**, then click **Record product**. DemoPro reuses the clicks it worked out last time instead of working them out again. Sign-in steps that type "the demo email" and "the demo password" are replayed too, but only on your product's own web address, and the demo password only goes into a password field. Steps that type a one-time or verification code can't be replayed. See [Common messages](#common-messages-and-what-to-do).
- After any new recording, click **Write script** again so the narration matches the new recording.

---

## Output: watch, download and keep versions

![The Output screen with no video yet](ui-screenshots/output.png)

On the Output screen, titled **Your Demo Library**, you watch, download and keep your finished videos. Choose your demo in **Select Project** at the top right.

If you haven't built a video yet, you'll see "No video yet. Approve the script on the Review screen and build the video." Click **Go to Review** to go back.

![The Output screen with a video, downloads and Create New Version](ui-screenshots/create-new-version.png)

### 1 Current Video: watch and download

1. **Version**: leave this on **Current output** to see your latest video. Saved versions appear here as "Version 2 · date · 1 video(s)".
2. **Export Preset**: if you've built more than one length, choose which one to show, for example "Website · 3-minute target".
3. Press play on the video.
4. Click **Download MP4** to save the video file.
5. Click **Download Captions (SRT)** to save the captions file. You can upload it with the video to YouTube, LinkedIn or a video player to show captions.

### 2 Demo Details: save a version

This box lists the project, goal, audience, length and when the video was last updated.

Click **Save This Version** to keep a permanent copy of the current videos, captions, script and brief (audience, length, tone and goal). It doesn't keep a copy of the click steps, product address or documents. You'll see "Version 1 is available." Save a version before you rebuild or change anything you might want to go back to: building again replaces the current video for that length.

If the button is grey, the note under it explains why. "Save requires valid current MP4 files…" means you need to build (or rebuild) the video first. "This unchanged output was just saved" means there's nothing new to save.

### 3 Version History: look at older versions

Every saved version is listed with its date and number of videos.

- Click **View v1** (or any version) to show it in the player above. Viewing never changes it.
- Click **Downloads** to download that version's video and captions.

### 4 Create New Version: refresh the demo after a product change

Use this when the product or its documents have changed and you want a new video with the same steps. It replays your saved clicks, including sign-in steps, and writes the script from your current documents. It doesn't change your steps: if the steps themselves need to change, edit them in Setup and record again on Review instead.

1. Read the note **I understand recorded actions may change the target website, screenshots are sent to AI, and AI may incur costs.** and tick the box if you agree.
2. Click **Create New Version**.
3. Wait. You'll see "Preparing your documents..." and then "Saving the current version and generating the next script…". DemoPro saves the current video as a version, replays the saved clicks, records the product again, and writes a new script.
4. When it's done, the Review screen opens with "New version ready. Review and approve the script on the Review screen."
5. Approve the segments and click **Build video**, as before.

If the box is greyed out, a yellow note starting "Not ready for safe replay and rollback:" says why. See [Common messages](#common-messages-and-what-to-do).

---

## How to write good click steps

DemoPro reads each step, looks at the buttons, links and fields that are on the screen, and decides what to click or type. Then it checks the screenshot against your expected screen. Clear steps give clean recordings.

**Rules of thumb**

1. **One action per step.** One click, one piece of typing, or one choice from a list.
2. **Use the exact words on the screen.** If the button says "Sign in", write "Click the Sign in button", not "Log in".
3. **Name the thing, not where it is or what colour it is.** DemoPro finds buttons by their text or label, not by colour or position.
4. **Describe the expected screen by what you would see.** Mention a heading, a list or a message that appears.
5. **Stay on the same website.** A first recording can follow a link to another site, but **Replay saved actions** and **Create New Version** refuse steps that go to a different website.
6. **For sign-in, say "the demo email" and "the demo password".** DemoPro fills in the login that was set up for it. Never write a real password in a step. Steps that type a one-time or verification code can be recorded, but **Replay saved actions** and **Create New Version** can't repeat them, because the code changes every time.
7. **Avoid steps you can't undo.** Don't delete real records, send emails or make payments.

**Good and bad examples**

| ✗ Not like this | ✓ Like this | Why |
|---|---|---|
| Log in and open the first project | 1. Type the demo email into the Email field<br>2. Type the demo password into the Password field<br>3. Click the Sign in button<br>4. Click the Website Redesign project | One action per step. |
| Click the blue button at the top right | Click the Add task button | Use the button's text, not its colour or position. |
| Type my password into the Password field (with the real password written in) | Type the demo password into the Password field | Never put real logins in steps. DemoPro fills them in. |
| Explore the dashboard | Click Dashboard in the top navigation | "Explore" isn't an action DemoPro can perform. |
| Expected screen: "Done" or "It works" | Expected screen: "Task list showing Prepare launch checklist as Open" | DemoPro checks the screen against this, so it must describe what's visible. |
| Expected screen: "The project is saved in the database" | Expected screen: "Projects list with a 'Saved' message at the top" | DemoPro can only check what's on screen. |
| Go to google.com and search for our product | Click the Help link | Steps that leave your product's website can't be replayed later. |

**A complete example** (the sample product, Tasklane):

| # | Instruction | Expected screen |
|---|---|---|
| 1 | Type the demo email into the Email field | Sign-in page with the email filled in |
| 2 | Type the demo password into the Password field | Sign-in page with the password hidden as dots |
| 3 | Click the Sign in button | Projects list with four project cards |
| 4 | Click the Website Redesign project | Website Redesign project page with its task list |
| 5 | Type Prepare launch checklist into the Task name field | Add a task form with the task name filled in |
| 6 | Click the Add task button | Task list showing Prepare launch checklist as Open |
| 7 | Click Mark done for the Prepare launch checklist task | Prepare launch checklist shown as Done |
| 8 | Click Dashboard in the top navigation | Dashboard with task counts and progress by project |

---

## Choosing an audience and a length

### Audience

You choose the audience in Setup. You can switch it later on the Review screen with **Rewrite for this audience**. The steps and the recording stay the same; only the wording changes.

| Audience | The narration focuses on | Style |
|---|---|---|
| **Executive** | Business value and outcomes | Concise and simple |
| **Technical** | How features work | Precise detail |
| **New user** | What to click and why it helps | Friendly instructions |
| **Investor** | The problem and the product's documented value | Confident, big picture |

### Length (Export preset)

| Preset | Video shape | Maximum length | Narration length | Captions |
|---|---|---|---|---|
| **Social — 60 seconds** | Square, for social feeds | Under 60 seconds | About 140 words in total | Shown on the video, and as a download |
| **Website — 3 minutes** | Widescreen | Under 3 minutes | About 420 words in total | Shown on the video, and as a download |
| **Full walkthrough** | Widescreen | No limit | About 2–3 words per second of each step | Download only (not shown on the video) |

**Tips**

- If your steps take a long time to perform, the Social preset may come out too long and the build will stop with a message saying so. Use fewer steps, or choose Website or Full walkthrough.
- **Build video** makes one length at a time: the one chosen in Setup. To make another length:
  1. Click **Save This Version** on Output if you want to keep the current video.
  2. Change **Export preset** in Setup and click **Save project**.
  3. On Review, click **Write script** so the narration fits the new length.
  4. Approve the segments and click **Build video**.

  On Output, choose between the lengths with **Export Preset**. The older length shows a "Stale current export" note, because it was built from the previous script. That's expected.

---

## Common messages and what to do

These are the messages you're most likely to see, in the words DemoPro uses. "…" stands for details that change each time.

### On the Setup screen

| Message | What it means | What to do |
|---|---|---|
| Please enter a value. | A required field is empty. | Fill in the field shown in red. |
| Enter http:// or https:// with a valid host and no embedded login details. | The Product URL isn't a valid web address. | Type the full address, starting with `http://` or `https://`, with no spaces, username or password. |
| Use one numbered step per line, for example: 1. Click Projects. | A pasted line doesn't start with a number. | Start every line with `1.`, `2.` (or `1)`, `2)`) and a space. |
| These numbered steps are already in the table. … | You pasted the same list twice. | Edit the rows in the table instead. |
| Click steps: add at least one instruction and expected screen. | There are no steps. | Add at least one step. |
| Step 3 — Expected screen: please enter a value. | A step is missing one of its two columns. | Fill in that cell. |
| Click steps: append or clear the pasted text before saving. | Text is still waiting in the paste box. | Click **Append numbered steps**, or empty the box. |
| Documentation: add at least one document to the list. | No documents are listed. | Upload a document and click **Add selected documents**. |
| Documentation: click Add selected documents, or clear the file chooser, before saving. | You chose files but didn't add them. | Click **Add selected documents** (or **Clear selected files**). |
| A document with that filename is already listed. … | A document with the same name is already there. | Use **Replace** on the listed document, or rename your file. |
| An uploaded document is empty. Choose a nonempty file. | The file has nothing in it. | Choose the correct file. |
| Use a plain PDF, Markdown or text filename without paths or reserved characters. | The file type or name isn't accepted. | Use a .pdf, .md or .txt file with a simple name. |
| On save, *N* saved browser action(s) will be cleared. … | You changed steps after recording. | Save, then record again on Review. |
| The project may be busy or require recovery. … | DemoPro is still working on this demo (for example, building a video). | Wait for that to finish, then try again. |
| This project's setup or documents changed on disk. … | The demo was changed somewhere else since you opened it. | Reopen the demo from **Open existing project**, then make your changes again. |
| Save failed. Previous files were restored; … | DemoPro couldn't save, but nothing was lost. | Try again. If it keeps failing, ask whoever installed DemoPro. |

### On the Review screen

| Message | What it means | What to do |
|---|---|---|
| Select a project above to review its script. … | No demo is chosen. | Choose your demo in the **Project** list. |
| No script yet for this project. Click **Record product**, then **Write script**. | You haven't written a script yet. | Record the product, then write the script. |
| Recording stopped after *X* of *Y* steps ok — screen did not match: … | The screen after a step didn't look like your Expected screen. | Read the reason. Make that step's instruction or expected screen clearer in Setup, save, and record again. |
| Recording stopped after *X* of *Y* steps ok — action failed: … | DemoPro couldn't find or use the button or field. | Use the exact on-screen words in the instruction, check the product is running, and record again. |
| Recording failed: … | Recording couldn't run, for example because a saved action can't be replayed or the AI service didn't respond. | Read the reason. Try again with **Replay saved actions** unticked. |
| A red error box with technical text after clicking **Record product** | Most likely the product isn't running or its address can't be reached. | Check that the product opens at the Product URL in your own browser, then record again. |
| Recording failed: Replay step *N* types into a one-time or verification code field. … | That step types a code that changes every time, so it can't be replayed. | Untick **Replay saved actions** and click **Record product** again. |
| Recording failed: Replay step *N* types a saved value into a credential field. … | A sign-in step has a real email, username or password written in. | In Setup, change the step to say "the demo email" or "the demo password", save, and record again with **Replay saved actions** unticked. |
| Recording failed: Replay step *N* uses a demo login placeholder that cannot be replayed. … | A saved step mixes the demo login with other text. | Untick **Replay saved actions** and click **Record product** again. |
| Recording stopped after *X* of *Y* steps ok — action failed: Replay step *N* stopped: the page is not on the product's address … | During replay, the product sent the browser to a different web address, so DemoPro didn't type anything there. | Check the Product URL in Setup is the address the product really uses, then record again with **Replay saved actions** unticked. |
| Recording stopped after *X* of *Y* steps ok — action failed: Replay step *N* stopped: the demo password can only be typed into a password field … | The saved step points at a field that isn't a password field, so the password wasn't typed. | Untick **Replay saved actions** and click **Record product** again. |
| Preparing your documents... | DemoPro is reading your documents before it writes or checks the script. | Wait. It only takes long the first time, or after you change the documents. |
| The script could not be written: Add at least one document on the Setup screen before writing the script. | The demo has no documents. | Add at least one document in Setup, save, then click **Write script** again. |
| The script could not be written: The documents have no readable text … | The documents contain no text DemoPro can read, for example a scanned PDF. | Add a document with selectable text in Setup, save, and try again. |
| The script could not be written: The project's documents could not be prepared. Try again. | Something went wrong while reading the documents. | Click **Write script** again. If it keeps happening, tell whoever installed DemoPro. |
| The script could not be written: action_log.json not found … | There's no recording yet. | Click **Record product** first. |
| … endpoint … failed: … | DemoPro couldn't reach the AI service it uses. | Wait a minute and try again. If it keeps happening, tell whoever installed DemoPro. |
| Segment *N*: the narration is empty — enter some text first. | You saved an empty narration. | Type some narration, then **Save edit**. |
| Segment *N*: save and re-check your edit before approving. | You edited the text but didn't save it. | Click **Save edit**, then **Approve**. |
| Save and re-check your narration edits before approving or building. | One or more cards have unsaved edits. | Open each edited card and click **Save edit**. |
| Segment *N* saved. *K* segment(s) not supported by the documentation: … | Your edit was saved, but some narration isn't backed by the documents. | Edit or rewrite those segments, or add a document that covers them. |
| Segment *N* was saved, but the accuracy check could not finish: … | Your text was saved but not checked. | Click **Save edit** again in a minute. |
| The script changed on disk. Your edit was not saved; … | The script was changed somewhere else. | Copy your text, click **Refresh narration from disk**, then paste and save again. |
| Video build failed: The social_60s video would be … over the 60s limit. … | The video is too long for this preset. | Shorten the narration with **Rewrite** ("make it shorter"), use fewer steps, or choose a longer preset. |
| Video build failed: Voiceover for segment *N* failed: … | The voice service didn't respond. | Click **Build video** again. Finished segments are kept. |
| Video build failed: A render is already in progress | A build is already running. | Wait for it to finish. |
| Video build failed: … record the demo again. | The recording is missing or shorter than the script expects. | Click **Record product**, then **Write script**, approve and build. |
| Video build failed: FFmpeg was not found. … | A video tool is missing from the computer running DemoPro. | Ask whoever installed DemoPro. |

### On the Output screen

| Message | What it means | What to do |
|---|---|---|
| No video yet. Approve the script on the Review screen and build the video. | Nothing has been built. | Click **Go to Review** and build the video. |
| Stale current export(s): … | That video was built from an older script. | Build the video again on Review if you want it to match the current script. |
| Save requires valid current MP4 files and a verified render manifest. … | The current video can't be checked. | Build the video again on Review, then save. |
| No render manifest: legacy videos can play, but captions cannot be verified. … | The video was made by an older DemoPro. | Build the video again to get captions. |
| Version *N* already contains these files. | Nothing changed since the last saved version. | No action needed. |
| Could not save this version. Check project files and try again. | Saving failed. | Try again. If it keeps failing, rebuild the video first. |
| Not ready for safe replay and rollback: Build a video on the Review page before creating a new version. | There's no video yet. | Build a video first. |
| Not ready for safe replay and rollback: Replay step *N* … | One of the saved steps can't be replayed, for example a one-time code step or a sign-in step with a real login written in. The rest of the message says which. | See the matching "Recording failed: Replay step *N*" row in the Review table. Or make the new version by hand: on Review, click **Record product** (with **Replay saved actions** unticked), then **Write script**, approve and build. |
| Not ready for safe replay and rollback: Add at least one document on the Setup screen before creating a new version. | The demo has no documents. | Add at least one document in Setup and save. |
| Not ready for safe replay and rollback: The existing video or approved script cannot be verified. … | The current video doesn't match the script. | Build the video again on Review. |
| Not ready for safe replay and rollback: ffprobe is required … | A video tool is missing. | Ask whoever installed DemoPro. |
| Could not create a new version. The existing output remains available; … | The new version failed. Your existing video is safe. | Check the product is running, then try again. |

---

## FAQ

**Does DemoPro make up video footage?**
No. Every frame comes from a real recording of your product. DemoPro writes the narration and adds the voice, captions and title cards.

**Can I record a desktop or phone app?**
No. DemoPro works only with products that run in a web browser.

**Where do I type the login password?**
Nowhere. Whoever installed DemoPro sets up the demo login once. You write sign-in steps like "Type the demo email into the Email field" and "Type the demo password into the Password field", and DemoPro fills in the login when it performs them. Ticking **Login required** alone doesn't sign in.

**Will DemoPro change things in my product?**
Yes. It really performs your steps, so anything they do (such as adding a task) really happens. Use a demo or test version of your product.

**What information goes to the AI services?**
- When DemoPro prepares your documents (automatically, before it writes or checks a script), their full text goes to an AI service in chunks.
- When writing and checking the script, your step text, your brief, and the parts of your documents that match each step.
- During recording, the text of the buttons and links on screen, and the screenshots. Screenshots can show the demo email, because it's typed on screen.
- When building the video, the narration text, which goes to the voice service.

The demo password is never sent and never saved in your demo's files.

**How long does a demo take?**
Roughly: recording about a minute, writing the script a minute or two, and building the video a few minutes. Reviewing the narration takes as long as you want.

**Do I have to approve every segment?**
Yes. **Build video** only works when every segment is approved. This keeps a person in charge of what the video says.

**Why is a segment marked "Not supported"?**
DemoPro couldn't find that claim in your documents. Change the wording, or add a document that covers it.

**Can I make the same demo for a different audience?**
Yes. Click **Save This Version** on Output to keep the current video. Then on Review, choose the audience under **Refine for audience**, click **Rewrite for this audience**, approve, and **Build video**.

**I changed my documents or steps. Will the video update by itself?**
No. Changing the setup never rebuilds the video by itself. For new steps, record again, write the script again, approve and build. For new or changed documents, click **Write script** again (DemoPro reads the new documents first), then approve and build. Or use **Create New Version** on Output, which does the recording and the script for you.

**How do I get a video with captions on YouTube or LinkedIn?**
Download the video with **Download MP4** and the captions with **Download Captions (SRT)**, then upload both.

**Can I undo deleting a project?**
No. Deleting removes everything, including saved versions.

---

## Glossary

| Term | Meaning |
|---|---|
| **Project** | One demo: its setup, documents, recording, script, videos and versions. Each project has an ID like `demo_20261201_0930`. |
| **Step** | One action in the demo, such as one click, with a description of the screen you expect afterwards. |
| **Expected screen** | What the screen should show after a step. DemoPro checks every screenshot against it. |
| **Brief** | The audience, length (export preset), tone and goal you set for a demo. |
| **Segment** | The piece of narration that goes with one recorded step. You edit and approve segments one by one. |
| **Supported** | DemoPro found the segment's claims in your documents. "Not supported" means it didn't. |
| **Sources** | The parts of your documents a segment's narration was based on. |
| **Preset** (Export preset) | The video's length and shape: Social (60 seconds, square), Website (3 minutes, widescreen) or Full walkthrough (no limit). |
| **Version** | A saved, unchangeable copy of a demo's videos, captions, script and brief at one point in time. "Current output" is the latest video, which hasn't necessarily been saved as a version. |
