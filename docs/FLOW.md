# How a message flows through the backend

Rounded boxes call a tool (it appears in `tool_calls`). Only the two boxes marked **model** use the language model.

## 1. Every message

```mermaid
flowchart TD
    A["POST /chat"] --> B{"booking_ref in context?"}
    B -- no --> R1["refuse"]
    B -- yes --> C{"mentions another booking?"}
    C -- yes --> R2["refuse"]
    C -- no --> D{"strict yes? (fixed patterns)"}
    D -- "yes, plan waiting" --> CONF["Confirm rebooking (section 6)"]
    D -- "yes, nothing waiting" --> R3["say nothing is waiting, or already done"]
    D -- no --> E{"plan waiting and strict no?"}
    E -- yes --> X["drop the plan"]
    E -- no --> F(["get_booking"])
    F --> G["Work out intent and who goes where:<br/>keyword rules + model, model output checked"]
    G --> H{"plan waiting?"}
    H -- "change word: but, move, instead..." --> H1["drop the waiting plan"] --> I
    H -- "unclear reply, no new plan" --> H2["show the held plan again"]
    H -- no / other question --> I{"intent"}
    I -- policy --> P["section 2"]
    I -- status --> S["section 3"]
    I -- alternatives --> AL["section 4"]
    I -- compensation --> CO["section 5"]
    I -- rebook --> RB["section 6"]
    I -- "smalltalk / clarify / refuse" --> T["fixed reply"]
```

Every turn is then written to `logs/events.jsonl`. If any lookup fails, the reply is "I couldn't check that".

## 2. Fare rules and policy (`route: rag`)

```mermaid
flowchart TD
    A{"about changing, fees or refunds?"}
    A -- yes --> B(["get_flight_status"])
    A -- no --> D
    B --> C{"cancelled, or departure 3h+ late?"}
    C -- yes --> C1(["retrieve: conditions"]) --> C2["fixed reply: no fees (Conditions §9, p.3)"]
    C -- no --> D(["retrieve: this fare family + general documents"])
    D --> E["model writes answer from those pages"]
    E --> F{"cites a page, and every number is on it?"}
    F -- yes --> G["reply with citations"]
    F -- no --> H["quote the best page instead"]
```

## 3. Flight status (`route: tool`)

```mermaid
flowchart LR
    A["the booking's current flights,<br/>or the one named"] --> B(["get_flight_status (every time)"]) --> C["fixed sentence<br/>+ rebooking offer if disrupted"]
```

## 4. Other flights (`route: tool`)

```mermaid
flowchart LR
    A(["get_flight_status"]) --> B(["find_alternatives: same day and next"]) --> C["add back seats this chat holds"] --> D["list options,<br/>warn if the group will not fit"]
```

## 5. Compensation (`route: tool`)

```mermaid
flowchart TD
    A["for each passenger: original flight and any replacement"] --> B(["get_flight_status"])
    B --> C["code: delay in minutes against the original arrival, notice period"]
    C --> D(["calculate_compensation, once per group with the same flights"])
    D --> E{"cause"}
    E -- "not published" --> F["not yet determined"]
    E -- "WX ATC SEC BIRD MED" --> G["€0"]
    E -- "TECH CREW OPS" --> H["band by distance, 50% reductions"]
    H --> I["mark provisional if not rerouted or not landed"]
```

## 6. Rebooking (`route: workflow`)

```mermaid
flowchart TD
    A(["get_flight_status"]) --> B{"disrupted?"}
    B -- no --> B1["quote the voluntary change fee, hold nothing"]
    B -- yes --> C(["find_alternatives"])
    C --> D{"said who goes where?"}
    D -- no --> D1["list options"]
    D -- yes --> E{"every child under 12 with someone 16+?"}
    E -- no --> E1["refuse, hold nothing"]
    E -- yes --> F(["hold_seats per flight, reusing existing holds"])
    F --> G{"all held?"}
    G -- no --> G1["stage failed, show what is left"]
    G -- yes --> H["stage confirm, set pending_action, ask for yes"]
    H -. "user says yes" .-> I(["get_flight_status: old and new flights"])
    I --> J{"still disrupted, new flights still flying?"}
    J -- no --> K["not rebooked: search again"]
    J -- yes --> L(["rebook"])
    L -- "201" --> M["stage done"]
    L -- "410 expired or refused" --> K
    L -- "no answer" --> N["say the outcome is unknown"]
```

## Where to look in the code

| Part | File |
|---|---|
| Order of checks and dispatch | `app/agent.py` |
| Intent and passenger assignment | `app/router.py` |
| Status, options, compensation and policy replies | `app/answers.py` |
| Rebooking and the children rule | `app/workflows/rebooking.py` |
| Compensation rules | `app/tools/compensation.py` |
| Document search | `app/rag/` |
| Logging | `app/analytics.py` |
