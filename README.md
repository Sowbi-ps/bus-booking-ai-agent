# Bus Booking AI Agent

An AI assistant that books bus tickets by chat and answers support calls about those bookings.
All buses, fares and passengers are made up. No real payments are taken.

## Progress

- [x] Step 1: Database
- [x] Step 2: Booking APIs
- [x] Step 3: Chat agent
- [x] Step 4: Policy answers
- [x] Step 5: Voice support calls
- [x] Step 6: Testing
- [ ] Step 7: Deployment

## Set up the database

You need PostgreSQL. In `psql`, from the folder holding these files:

```
CREATE DATABASE busbooking;
\c busbooking
\i schema.sql
\i seed.sql
\i policies.sql
\i support.sql
\i add_trips.sql
```

`schema.sql` deletes existing data each time it runs. Trip dates are set relative to the day you
load `seed.sql`, so run
`add_trips.sql` again when the trips are in the past. It adds daily buses for the next 14 days and keeps your bookings.

## Run the APIs

You need Python 3.12 or newer. In Terminal, from this folder:

```
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn main:app --reload
```

Then open http://127.0.0.1:8000/docs to try each API in the browser.

The app connects to `busbooking` on your own computer. To use another database, set `DATABASE_URL`.

| API | What it does |
|---|---|
| `GET /buses` | Search buses by city and date |
| `GET /trips/{trip_id}/seats` | Show free seats |
| `POST /holds` | Hold a seat for 5 minutes |
| `POST /holds/release` | Free a held seat |
| `POST /bookings` | Confirm a held seat and get a PNR |
| `POST /bookings/status` | Check a booking (PNR and phone) |
| `POST /bookings/cancel` | Cancel a booking and record the refund |
| `POST /policies/search` | Find policy sections by meaning |
| `POST /support-requests` | Ask for a human to call back |

## Chat with the agent

You need an OpenAI API key with credit. Make your private settings file and open it:

```
cp .env.example .env
open -e .env
```

Paste your key after `OPENAI_API_KEY=` and save. Git ignores `.env`, so the key is never uploaded.
Load the policies once, and again whenever you change one:

```
.venv/bin/python load_policies.py
```

Keep the APIs running, and in a second Terminal window run:

```
.venv/bin/python -m streamlit run chat.py
```

The agent uses `gpt-6-luna`. To use another model, add a line such as `OPENAI_MODEL=name` to `.env`.

## Speak on the chat page

Press the microphone in the message box, speak for up to 30 seconds, and send. This works online
too. Your recording is sent to OpenAI and turned into words, and your browser reads the reply
aloud. Bookings and cancellations still need a click on Yes.

## Talk to the agent

The voice packages need Python 3.13, so they get their own environment. Use headphones if you can.

```
python3.13 -m venv .venv-voice
.venv-voice/bin/python -m pip install -r requirements-voice.txt
.venv-voice/bin/python voice.py console
```

Keep the APIs running. Press Control + C to end the call.

It is the same agent with speech added: speech to text, then the agent, then text to speech.
LiveKit handles the sound and notices when the caller stops talking. Before booking or cancelling,
the app reads out the details, and our own code decides whether the answer was a clear yes. An
unclear answer is asked once more, then counts as no.

Known limits: the caller can't interrupt the agent, letters in a PNR can be misheard, and there is
no real phone number yet. Speech is sent to OpenAI.

## How the agent works

```
think  ->  act  ->  back to think, or approve  ->  back to think
```

- **think:** the AI replies or picks a tool
- **act:** our code calls the booking API
- **approve:** our code pauses until the customer clicks Yes or No

The approval is a pause in the code, not an instruction to the AI, so the AI can't skip it. The AI
never sees the hold code. Chat messages, including names and phone numbers, are sent to OpenAI, so
use made-up details.

## How policy answers work

The files in `policies/` are split at their headings, and each section is stored with an embedding
that represents its meaning. A question is turned into an embedding too, and pgvector finds the
three closest sections. The AI must answer from those or say it doesn't know.

Refunds are calculated by code, never by the AI. The rules are in `REFUND_RULES` in `main.py` and
must match `policies/refunds.md`. If the refund changes between the question and the Yes, the
booking is not cancelled.

## No double booking

Holding a seat locks its database row, so two people can't take the same one. To see it, keep the
API running and run `.venv/bin/python try_double_booking.py` in another window: 20 people ask for one seat
and only one gets it.

## Tests

Both kinds use a separate database called `busbooking_test`, which they create and erase themselves.

```
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest
.venv/bin/python -m tests.ai_tests
```

- **Code tests** (39) check fixed rules such as double booking, refunds, privacy and approval. They
  don't use OpenAI.
- **AI tests** (30) send sample messages to the real model and check which tool it used, with which
  details, and what it said. Results go to `ai_test_results.md`. This uses a little OpenAI credit.

## Put it online with Azure

1. Push the code to GitHub. The workflow in `.github/workflows` runs the code tests, then builds a
   Docker image and stores it as a GitHub package.
2. Make that package public, so Azure can download it. It contains the code but no keys.
3. In Azure Cloud Shell (Bash), upload `deploy/azure.sh` and run `bash azure.sh`.

Only the chat page can be reached from the internet. It asks for a password and accepts 100
messages a day. Keys are stored as Azure secrets. The app stops when nobody is using it, but the
database keeps running. The microphone button works online. Live calls (`voice.py`) run only on your
own computer.

To delete everything: `az group delete --name bus-booking`

## Tables

| Table | What it holds |
|---|---|
| `buses` | Operator and bus type |
| `trips` | One journey by a bus, with route, departure, arrival and fare |
| `seats` | Every seat on a trip: available, held or booked |
| `bookings` | PNR, passenger, seat and any refund |
| `policies` | Policy sections and their embeddings |
| `support_requests` | Callback requests for a human |
| `message_counts` | Messages per day in the online demo |

A unique index on `bookings` stops one seat from having two confirmed bookings.
