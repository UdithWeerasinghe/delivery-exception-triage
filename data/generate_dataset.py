"""Generate the synthetic delivery exception data. Nothing here is real.

Three files are written next to this script:

  train.csv           Training data.
  eval.csv            Fixed evaluation data. Its sentence templates never appear in
                      train.csv, so the score measures unseen wording, not memory.
  train_degraded.csv  The same training data after a simulated labelling mistake:
                      most food safety rows were logged as late deliveries. It is used
                      to prove that the quality gate stops a bad model.

Names, phone numbers and similar details are already placeholders ([NAME], [PHONE])
because the application redacts reports before they reach the model.

Run: python data/generate_dataset.py
"""

import csv
from pathlib import Path
import random

HERE = Path(__file__).resolve().parent
SEED = 2026
TRAIN_ROWS_PER_CLASS = 90
EVAL_ROWS_PER_CLASS = 40
DEGRADED_SHARE = 0.75

PRODUCTS = {
    "chilled": ["chicken breast", "fresh salmon", "yoghurt tubs", "minced beef", "milk crates",
                "prawns", "cream cheese", "sliced ham", "pork ribs", "mozzarella"],
    "frozen": ["frozen fries", "ice cream tubs", "frozen peas", "frozen fish fillets",
               "frozen burger patties", "frozen dough"],
    "dry": ["basmati rice", "flour sacks", "tomato cans", "pasta boxes", "olive oil bottles",
            "sugar bags", "paper towels", "coffee beans", "lentils", "soy sauce bottles"],
}
SITES = ["the harbour branch", "our city cafe", "the hotel kitchen", "the airport outlet",
         "the school canteen", "our main restaurant", "the hospital kitchen", "the beach grill"]

TRAIN = {
    "food_safety": [
        "The {chilled} arrived at {hot} degrees and felt warm to the touch.",
        "{frozen} on {order} had completely thawed by the time it reached {site}.",
        "Probe reading on the {chilled} was {hot}C at receiving, above our limit.",
        "The {chilled} smells off and the packaging is swollen.",
        "Use by date on the {chilled} has already passed.",
        "Driver said the fridge unit in the truck stopped working, the {chilled} is soft and wet.",
        "We found mould on the {chilled} delivered to {site}.",
        "The cold chain log shows the trailer went up to {hot} degrees for two hours.",
        "{frozen} was melted and refrozen, there is ice all over the inside of the box.",
        "The {chilled} is discoloured and slimy, the kitchen refuses to use it.",
        "There were insects inside the {dry} we received.",
        "The {chilled} was left on the loading dock in the sun and is now warm.",
        "Temperature on arrival was {hot} degrees for the {chilled}, we have not put it in the fridge.",
        "Refrigeration failed on the route and the {frozen} is dripping.",
        # Labelling rule: a report that mentions lateness and a temperature or spoilage
        # problem is always food safety, because holding the stock is the urgent action.
        "Delivery was {hours} hours overdue and the {chilled} had already warmed up to {hot} degrees.",
        "Because of the delay the {frozen} did not stay cold and started to melt.",
        "Driver was very late again and this time the {chilled} is no longer chilled.",
    ],
    "late_delivery": [
        "The truck has not arrived yet, it was due at {time}.",
        "Our delivery for {order} came {hours} hours late and missed the lunch service.",
        "Still waiting for {order}, nobody can tell us where the driver is.",
        "Driver reached {site} after closing time and left again.",
        "The delivery window was {time} but the truck only came in the evening.",
        "Route was delayed by traffic and we are running {hours} hours behind.",
        "The tracking has not moved since {time} and the order is overdue.",
        "Our morning drop did not show up today at {site}.",
        "The driver went to the wrong address and will be {hours} hours late.",
        "Vehicle broke down on the highway so the stop at {site} is delayed.",
        "Second time this week that the truck comes late to {site}.",
        "Please tell us the new arrival time, the delivery slot at {time} was missed.",
        "No sign of the delivery and the kitchen opens soon.",
        "Order {order} was promised for {time} and it is still on the road.",
    ],
    "missing_or_wrong_items": [
        "We ordered {qty} cases of {dry} and received only {less}.",
        "{order} is missing the {chilled}, it is on the invoice but not in the truck.",
        "You sent {dry} instead of {dry2}.",
        "Two boxes are short on {order}, please send the rest.",
        "The wrong product was delivered to {site}, we never ordered {dry}.",
        "Picked quantity does not match the delivery note for {dry}.",
        "The {frozen} was not on the pallet, everything else was there.",
        "We got another customer's pallet, the labels show a different account.",
        "Count at receiving is {less} but the paperwork says {qty}.",
        "Item swapped without asking us, we needed {dry} and got {dry2}.",
        "One full pallet of {dry} never came off the truck.",
        "Substitution on {order} is not what the chef wanted.",
        "The {dry} is the wrong size, we asked for the large pack.",
        "Short delivery again, {less} of {qty} cases received at {site}.",
        "The {chilled} we ordered never came, the rest of {order} is complete.",
        "Some lines from {order} were not delivered to {site}.",
    ],
    "damaged_goods": [
        "The cartons of {dry} were crushed when we opened the truck.",
        "{less} bottles were broken and there is glass in the box.",
        "The pallet tipped over and the {dry} is torn open.",
        "Packaging on {dry} is ripped and the contents spilled out.",
        "Several cans on {order} are badly dented.",
        "Boxes of {dry} got soaked by rain and fell apart.",
        "Driver dropped a case of {dry} while unloading at {site}.",
        "The shrink wrap was cut and half the {dry} is smashed.",
        "We are refusing {less} cases of {dry} because of crushed corners.",
        "Olive oil leaked over everything on the pallet for {order}.",
        "The forklift went through a case of {dry}.",
        "The crate was cracked and the {dry} is not sellable.",
        "Broken seal and split bags on the {dry}, photos attached.",
        "The bottom layer of the pallet is squashed flat.",
    ],
    "billing_dispute": [
        "We were charged twice for {order}.",
        "The price on the invoice for {dry} is higher than our contract price.",
        "The credit note for last week has still not been posted to our account.",
        "Invoice shows {qty} cases but we agreed on a different rate.",
        "Please correct the tax amount on the invoice for {order}.",
        "The promotion discount on {dry} was not applied to the bill.",
        "Our statement shows an unpaid balance that we settled last month.",
        "A fuel surcharge was added to {order} and nobody told us about it.",
        "We need a refund for the returned {dry}, the account still shows the charge.",
        "The invoice went to the wrong billing account.",
        "Payment was taken two times from our account for the same order.",
        "Why is there a restocking fee on this month's statement?",
        "The invoiced total does not match the quote we signed.",
        "Please send a corrected invoice, the unit price for {dry} is wrong.",
    ],
}

EVAL = {
    "food_safety": [
        "Kitchen staff checked the {chilled} and it was {hot} degrees inside the box.",
        "{frozen} came in soft and defrosted, water is running out of the carton.",
        "The {chilled} has a bad smell and we do not want to serve it.",
        "The {chilled} expired yesterday according to the label.",
        "The cooler on the vehicle was off and all the {chilled} got warm.",
        "The {chilled} looks spoiled, please advise what to do with it.",
        "Temperature logger reads {hot}C, the {frozen} is thawed.",
        "Found a dead insect in the {dry} at {site}.",
        "The truck came {hours} hours late and the {chilled} was warm on arrival.",
        "Our chef refuses the {chilled}, it is slimy and warm.",
    ],
    "late_delivery": [
        "It is past {time} and the driver has still not come to {site}.",
        "The delivery showed up {hours} hours after the agreed slot.",
        "Where is our truck, {order} should have been here at {time}.",
        "The driver is stuck in traffic and will miss the delivery window at {site}.",
        "We had to open without stock because the truck was so late.",
        "Nobody arrived this morning, the order is overdue by {hours} hours.",
        "Stop at {site} was skipped and the driver will come back tomorrow.",
        "The arrival time keeps moving, first {time} and now the evening.",
        "The vehicle had a flat tyre so our delivery is delayed.",
        "The {chilled} order has not arrived, the truck is running {hours} hours late.",
    ],
    "missing_or_wrong_items": [
        "Only {less} cases of {dry} were delivered, the order was for {qty}.",
        "The {dry} is not in the delivery although it is on the note.",
        "We received {dry} but we ordered {dry2}.",
        "Several items are missing from {order}.",
        "This pallet belongs to another customer, please collect it from {site}.",
        "Received count is short by {less} cases.",
        "The {chilled} was left out of the delivery to {site}.",
        "You delivered the small pack of {dry}, we asked for the large one.",
        "Wrong item on the truck, {dry} instead of {dry2}.",
        "The invoice lists {qty} cases of {dry} but only {less} were on the pallet.",
    ],
    "damaged_goods": [
        "Half of the {dry} is crushed and cannot be sold.",
        "Bottles smashed in transit, there is broken glass on the pallet.",
        "The boxes for {order} are torn and the {dry} spilled in the truck.",
        "{less} cans of {dry} are dented, we refuse them.",
        "The pallet fell over during unloading at {site} and cases split open.",
        "The {dry} cartons are wet from rain and ripped.",
        "Cracked crate, the {dry} is leaking everywhere.",
        "The driver dropped our order and the packaging is broken.",
        "Seal is broken and the bags of {dry} are split.",
        "Everything on the bottom of the pallet was squashed, please collect the damaged cases.",
    ],
    "billing_dispute": [
        "We paid {order} already but the statement still shows it as open.",
        "The invoice price for {dry} is not the contract price.",
        "The same order was charged two times on our account.",
        "We are still waiting for the credit note for the returned {dry}.",
        "The discount we agreed on is missing from the invoice.",
        "There is an extra delivery fee on the bill for {order}.",
        "Please check the tax on our last invoice, the total is wrong.",
        "The refund has not reached our account yet.",
        "Our bill shows {qty} cases at the old rate, please fix the unit price.",
        "Wrong company name on the invoice, we need a corrected one for our accounts team.",
    ],
}

# Short extra sentences make the text noisier and closer to real reports.
OPENERS = ["", "", "", "Hello, ", "Hi team, ", "Urgent: ", "This is [NAME] from {site}. "]
CLOSERS = ["", "", "", " Please call [PHONE].", " Contact [NAME] on [PHONE].", " Order {order}.",
           " Please reply today.", " Thank you.", " The driver was [NAME]."]


def fill(template, rng):
    dry, dry2 = rng.sample(PRODUCTS["dry"], 2)
    quantity = rng.randint(6, 40)
    text = template.format(
        chilled=rng.choice(PRODUCTS["chilled"]),
        frozen=rng.choice(PRODUCTS["frozen"]),
        dry=dry,
        dry2=dry2,
        site=rng.choice(SITES),
        order=f"DO-{rng.randint(10000, 99999)}",
        hot=rng.randint(9, 19),
        hours=rng.randint(2, 6),
        time=rng.choice(["6 am", "7:30 am", "9 am", "11 am", "2 pm"]),
        qty=quantity,
        less=rng.randint(2, quantity - 1),
    )
    return text[0].upper() + text[1:]


def build(templates, rows_per_class, rng):
    rows, seen = [], set()
    for label, sentences in templates.items():
        count = 0
        while count < rows_per_class:
            index = count % len(sentences)
            opener = fill(rng.choice(OPENERS) or " ", rng).strip()
            closer = fill(rng.choice(CLOSERS) or " ", rng).strip()
            text = " ".join(part for part in (opener, fill(sentences[index], rng), closer) if part)
            if text in seen:
                # Templates without slots repeat quickly. Accept another opener or closer.
                if rng.random() < 0.9:
                    continue
                text = f"{text} (report {count})"
            seen.add(text)
            rows.append({"text": text, "label": label})
            count += 1
    rng.shuffle(rows)
    return rows


def degrade(rows, rng):
    """Relabel most food safety rows as late deliveries, a realistic logging mistake."""
    result = []
    for row in rows:
        mislabelled = row["label"] == "food_safety" and rng.random() < DEGRADED_SHARE
        result.append({**row, "label": "late_delivery" if mislabelled else row["label"]})
    return result


def write(name, rows):
    with (HERE / name).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["text", "label"], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"{name}: {len(rows)} rows")


def main():
    train = build(TRAIN, TRAIN_ROWS_PER_CLASS, random.Random(SEED))
    write("train.csv", train)
    write("eval.csv", build(EVAL, EVAL_ROWS_PER_CLASS, random.Random(SEED + 1)))
    write("train_degraded.csv", degrade(train, random.Random(SEED + 2)))


if __name__ == "__main__":
    main()
