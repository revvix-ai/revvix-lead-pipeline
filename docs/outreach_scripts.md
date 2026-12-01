# Revvix outreach scripts (pilot)

## Generate an opportunity-based draft

From the project folder with the virtual environment active, run `python outreach.py list` to see the [48 business opportunities](outreach_signals.md#business-opportunities-for-healthcare-outreach). Use `python outreach.py scan https://clinic.example` with the real URL to get evidence candidates for eight opportunities. Review the cited instructions and any external intake, booking, or referral routes before choosing what to mention.

For example, after verifying that a referral page asks providers to fax a referral and call to confirm it arrived, generate a draft for opportunity 7:

```sh
python outreach.py draft 7 --clinic "Example Clinic" --observation "Your referral page asks providers to call after faxing a referral."
```

For an internal workflow such as authorization renewals, leave out the observation to start with a discovery question:

```sh
python outreach.py draft 18 --clinic "Example Clinic"
```

The [playbook](outreach_signals.md) includes example wording for all 48 opportunities. Copy an **If verified** example into `--observation` after adapting it to the clinic. Use **Ask** examples for discovery when you have no verified detail.

Both commands print an email and a short message with a question and an offer tailored to the opportunity. Review the wording and fill in the signature. If a clinic already has a working solution, choose another opportunity or skip the lead. The numbers refer to the new catalog. For instance, referral receipt is now **7** and **12** now covers missed visits.

## Write the first email by hand

Use the same structure as a generated draft. Open with one verified observation if you have one. Ask how the clinic handles that workflow today, then offer to share an idea tied to the opportunity. Include your name, Revvix, your postal address, and a way to opt out.

Replace the placeholders in the follow-up and phone scripts with details from your pilot tracker.

## One follow up (only if no reply after 4 or 5 days, same thread)

Hi {Owner first name},

Just checking this reached you. If now is not a good time, no problem at all. Reply "no" and I will not write again.

{Your name}

After that, stop. Never email someone who replied "no" or asked to be removed. Mark opted_out yes.

## Phone script

Best times: 9:30 to 11:30 and 2:00 to 4:00, Texas time (Central). Avoid Monday morning.

### Front desk answers

"Hi, this is {your name} with Revvix. Could I speak with {Owner first name}? It is a quick question about how new {families / referrals} reach the clinic."

If they ask what it is about:
"We build simple intake and referral request tools for clinics. I just want to ask {Owner first name} one question. It takes under a minute."

If the owner is not available:
"No problem. When is a good time to call back?" Write it in notes.

### Owner answers

1. Permission:
"Hi {Owner first name}, this is {your name} from Revvix. This is a cold call, so feel free to tell me it is a bad time. Do you have 30 seconds?"

2. One question (ABA, Speech, OT):
"When a new family wants to get started with you, how does that usually happen today? Phone, email, a form?"

   One question (Home Health):
"When a hospital or doctor's office sends you a referral, how does it usually reach you today? Fax, phone, email?"

3. Listen. Then ask:
"Is any part of that slow or annoying for you or your staff?"

4. If yes:
"That is exactly what we are building tools for. Would it be OK if I emailed you a short note with two or three ideas? Just a few lines, no links."
Get their email. Mark replied yes and interested yes.

5. If no:
"Totally fair, thanks for being straight with me. Would you like me to take you off my list?"
If yes, mark opted_out yes.

### Voicemail (leave once, then try one more call another day)

"Hi {Owner first name}, this is {your name} from Revvix. I had a quick question about how new {families / referrals} get started with {Clinic name}. My number is {your number}. Again, {your number}. Thanks."

### If they ask about patient data or HIPAA

"Right now we only work on the front door: contact, booking and referral requests. We do not touch patient records."

Never ask for or write down anything about patients.
