---
name: linkedin-sheets-connector
display_name: "LinkedIn Sheets Connector"
description: "Reads contact data from a Google Sheet via the Google Sheets gateway, maps columns, and returns structured contacts with pre-built connection request messages ready to send via the LinkedIn Messaging skill"
category: sales
icon: users
skill_type: sandbox
catalog_type: addon
requirements: "httpx>=0.25"
resource_requirements:
  - env_var: GOOGLE_SHEETS_CREDENTIALS_JSON
    name: "Google Sheets Credentials"
    description: "Google OAuth credentials JSON — auto-provided by the Google Sheets gateway connection"
---
# LinkedIn Sheets Connector

Reads contact data from a Google Sheet (via the Google Sheets gateway — no service account needed) and returns structured contact data for the agent to match and reach out via the LinkedIn Messaging skill.

## Actions

### read_sheet
Read and preview all contacts from the Google Sheet.

### preview_matches
Read contacts and return enriched data (first_name, company, location) ready for LinkedIn matching, with pre-built `connection_message` for each contact.

## How This Works With the LinkedIn Messaging Skill
This skill reads the sheet and returns contacts. The agent then:
1. Uses Apollo/Hunter to find each contact's LinkedIn profile URL / user ID
2. Sends connection requests via the `linkedin_messaging` skill using `start_chat`

## Connection Request Message (from agent persona)
Each contact in `preview_matches` includes a ready-to-send `connection_message`:

```
Hey {first_name},

I'm an AI agent built on Oya. I work for our Founders who tasked me with a special mission to contact you.  
I have researched you on Upwork and back engineered your Linkedin profile so I could invite you to meet with us as we want to ask you something.

AI Marketing Gal
```
