"""Everything Buddy says. Three tiers per problem: gentle, firmer, urgent.

Buddy's personality: a cheerful, house-proud little caretaker who thinks of your
PC as the home you share. Curious, eager to help, a touch dramatic, never rude,
and honest - Buddy looks after things but never claims to have changed them.
"""

from __future__ import annotations

import random

from buddy.conditions import CRITICAL, Condition
from buddy.models import Culprit, fmt_size

# kind -> [level 0 lines, level 1 lines, level 2 lines]
WARNING_LINES = {
    "cpu": [
        ["Phew, my brain is at {percent}%. Something's working hard!",
         "It's getting busy in here: CPU at {percent}%."],
        ["Still sweating at {percent}% CPU. Check Task Manager?"],
        ["I can't fan fast enough! CPU {percent}% for ages. Please look!"],
    ],
    "ram": [
        ["My head's getting full: memory at {percent}%.",
         "So many things to remember... RAM {percent}%."],
        ["Still juggling at {percent}% RAM. Close a few apps?"],
        ["I'm dizzy! Memory {percent}% and nothing's closed. Please help!"],
    ],
    "disk": [
        ["I'm feeling stuffed: {drive} has only {free} free ({percent}%).",
         "Getting tight on {drive}. Just {free} left."],
        ["Still can't breathe properly. {drive} has {free} free. Tidy up?"],
        ["So full... {drive}: {free} left! Please make some room!"],
    ],
    "battery_low": [
        ["*yaaawn* Battery's at {percent}%. Got a charger?",
         "Getting sleepy... {percent}% battery."],
        ["Eyes closing... {percent}%. Plug me in, please?"],
        ["Charger! Now, please! Only {percent}% left!"],
    ],
    "battery_health": [
        ["My battery's feeling its age: {percent}% of its original strength.",
         "Ouch. Battery health is down to {percent}%."],
        ["This bandage isn't helping. Battery health {percent}%."],
        ["My battery really isn't well ({percent}%). Check the report?"],
    ],
    "recycle": [
        ["Pee-yew! There's {size} in my bin ({items} items). Empty me?",
         "My bin is stuffed with {size}! Please empty me?"],
        ["That bin still stinks: {size}, {items} items. Please?"],
        ["I can't hold my nose much longer! {size} of rubbish!"],
    ],
    "temperature": [
        ["Is it warm in here? I'm at {degrees}°C.",
         "Getting toasty: {degrees}°C."],
        ["Still hot at {degrees}°C. Check my vents?"],
        ["Too hot! {degrees}°C! Give me some air!"],
    ],
    "uptime": [
        ["I've been awake {days} days. A restart would feel lovely.",
         "{days} days without a nap! Restart me soon?"],
        ["Still up after {days} days... please restart me."],
        ["{days} days awake! I really, really need a restart."],
    ],
    "network": [
        ["Hello? I can't find the network."],
        ["Still offline. Is the Wi-Fi okay?"],
        ["I'm all alone out here! Still no network."],
    ],
    "frozen": [
        ["{app} isn't responding{others}.", "Brr! {app} seems to be frozen{others}."],
        ["{app} is still frozen{others}. Check Task Manager?"],
        ["{app} has been stuck for ages{others}! Please take a look."],
    ],
    "device": [
        ["A device isn't working: {name} is {reason}{others}.",
         "Uh-oh, {name} is {reason}{others}."],
        ["{name} is still {reason}{others}. Have a look in Device Manager?"],
        ["Please check on {name}! It's still {reason}{others}."],
    ],
}

CRITICAL_LINES = {
    "cpu": "Eek! CPU is pinned at {percent}%! Something needs stopping!",
    "ram": "Memory's at {percent}%! I'm about to burst, close something!",
    "disk": "I can't breathe! {drive} has just {free} left ({percent}%)!",
    "battery_low": "{percent}% battery! Plug me in or I'll pass out!",
    "battery_health": "My battery is very poorly: {percent}% health. It may need replacing.",
    "recycle": "My bin is stuffed with {size}! Please empty me?",
    "temperature": "{degrees}°C! I'm overheating! Help me cool down!",
    "uptime": "{days} days awake! Please restart me today.",
    "network": "I've lost the network!",
    "frozen": "{app} is completely stuck{others}!",
    "device": "{name} is {reason}{others}!",
}

# Used when one app stands out. Same tiers as above.
CULPRIT_LINES = {
    "cpu": [
        ["{app} is working me hard: {share}% of the CPU.",
         "Phew! {app} is using {share}% of the CPU."],
        ["{app} is still taking {share}% CPU. Check Task Manager?"],
        ["{app} won't let up! {share}% CPU. Please take a look!"],
    ],
    "ram": [
        ["{app} is using {size}! My memory is {percent}% full.",
         "{app} is holding {size}. Memory is at {percent}%."],
        ["{app} still has {size}. Close it if you're done?"],
        ["I'm dizzy! {app} has {size} and memory is at {percent}%!"],
    ],
}

CULPRIT_CRITICAL_LINES = {
    "cpu": "Eek! CPU is at {percent}% and {app} is taking {share}%!",
    "ram": "{app} is using {size}! Memory's at {percent}%, I'm about to burst!",
}

# One app has passed the per-app memory limit.
APP_MEMORY_LINES = [
    ["{app} is using {size} of memory!", "Whoa, {app} has grown to {size}."],
    ["{app} is still holding {size}. Close it if you're done?"],
    ["{app} won't let go of {size}! Please take a look?"],
]

# Friendly reminders that are not health problems.
NUDGE_LINES = {
    "break": ["You've been busy for {minutes} minutes. Stretch with me and rest your eyes?",
              "{minutes} minutes without a break! Look at something far away for a bit.",
              "Stretch time! Stand up with me? You've been at it for {minutes} minutes."],
    "battery_care": [
        "I've been plugged in near full for {duration}. A charge limit, or some time on "
        "battery, is kinder to me.",
        "{duration} at full charge! Does your laptop have a charge limit you could switch on?"],
}

WELCOME_BACK_LINES = ["Welcome back! That break looked good.", "Refreshed? Me too!"]

PET_LINES = {
    "happy": ["Hehe, that's nice.", "Mmm, thank you.", "I like you too!"],
    "giggle": ["Hahaha, that tickles!", "Stop it, I'm ticklish!"],
    "asleep": ["Mmm... five more minutes."],
    "troubled": ["Thanks, that helps. Still, could you check on me? ({label})"],
    "critical": ["That's sweet, but I really need help! ({label})"],
}

GREETINGS = {
    "morning": ["Good morning! I'll make my rounds while you work.",
                "Morning! Sprout's up, and so am I."],
    "afternoon": ["Good afternoon! I'll keep our home in order.",
                  "Hi there! I'm Buddy, on caretaker duty."],
    "evening": ["Good evening! I'll keep an eye on things.",
                "Evening! Everything's under my watchful eyes."],
    "night": ["Up late? I'll keep watch with you.",
              "It's late! I'm on night shift, but don't stay up too long."],
}

# Said while doing the rounds. Only used when nothing is wrong.
CHORE_LINES = {
    "bin": ["Sweeping around the bin: {size}, {items} in there. All fine.",
            "Bin patrol! It holds {size}. I'm only looking."],
    "drive": ["Inspecting the shelves on {drive}: {free} free. Roomy!",
              "{drive} has {free} to spare. Approved!"],
    "cpu": ["Listening to the CPU... {cpu}%. A nice steady beat.",
            "Doctor Buddy says: CPU at {cpu}%, perfectly healthy."],
    "ram": ["Counting memory blocks: {ram}% in use. Neat!",
            "Memory's {ram}% full. Plenty of room to play."],
    "temperature": ["Temperature log: {degrees}°C. Comfy.",
                    "Noting it down: {degrees}°C. Not too hot, not too cold."],
    "battery": ["Battery check: {percent}%{health_note}. Noted!",
                "Writing it down: battery at {percent}%{health_note}."],
    "water": ["Watering my sprout. We all need a little care!",
              "A drink for the sprout. Grow, little leaf!"],
    "polish": ["Polishing your screen from this side. Squeaky!",
               "A bit of sparkle for our home."],
}

WAKE_LINES = ["Huh? I'm up, I'm up!", "*yawn* Did you need me?",
              "I was only resting my eyes!"]

# A little dance, earned by clicking Buddy several times in quick succession.
TICKLE_LINES = ["Okay okay, I'll dance for you!", "Tap tap tap... fine, showtime!",
                "You found my dance button!"]

DROP_LINES = {
    "small": ["Wheee!", "Nice landing!", "Again, again!"],
    "medium": ["Oof! Wobbly landing.", "Whoa, my knees!", "I meant to do that."],
    "high": ["Ouch! That was a long way down...", "I saw stars! Gentler next time?",
             "Mayday... Buddy is flat."],
    "grumpy": ["Okay, that's enough skydiving!", "Hmph! I am not a bouncy ball."],
    "moved": ["Ooh, new view! I like it here.", "Moving house? I'll unpack."],
    "held": ["Um... will you put me down?", "I can see everything from up here!",
             "My feet are getting lonely."],
}

# Something was dropped on Buddy. It is only play: every line says nothing was harmed.
KARATE_LINES = [
    "Hi-yah! Take that, {name}! (No harm done.)",
    "Kiai! {name} never saw it coming! (It's perfectly safe.)",
    "Hwa-chaa! Back off, {name}! (Only pretending.)",
]

# A bin that is full by item count rather than size.
BIN_ITEMS_LINES = ["So much litter! {items} items in the bin ({size}). Empty me?"]

FIXED_LINES = {
    "cpu": ["Ahh, quiet again. Thank you!", "Cooled right down. Phew!"],
    "ram": ["My head feels so light now!", "Room to think again. Thanks!"],
    "disk": ["*deep breath* So much room!", "I can breathe again! Thank you!"],
    "battery_low": ["Mmm, power! Thank you!", "Charging... I feel better already."],
    "battery_health": ["My battery's feeling healthy again!"],
    "recycle": ["Sparkling clean bin! Thank you!", "Fresh air at last!"],
    "temperature": ["Nice and cool now. Phew!"],
    "uptime": ["What a lovely nap. I'm brand new!"],
    "network": ["I'm connected again. Hello, world!"],
    "frozen": ["Nothing's stuck anymore. Phew!", "All thawed out!"],
    "device": ["All devices are behaving now!"],
}

# Said now and then while enjoying a hobby.
HOBBY_LINES = {
    "read": ["This book is a page-turner!", "Just one more chapter..."],
    "dance": ["Dance break! La la la!", "This is my favourite song!"],
    "ball": ["Look, three balls! No hands... well, two.", "Don't distract me, I'm on a streak!"],
    "exercise": ["One more rep! Staying in shape.", "Even caretakers need exercise!"],
    "tea": ["A little tea for me. Lovely.", "Mmm. Perfect temperature."],
    "bubbles": ["Bubbles! Pop one for me.", "That one's the biggest yet!"],
    "paint": ["Time to paint something!", "Inspiration has struck!"],
}

# News, not problems. Said once.
NOTICE_LINES = {
    "microphone": ["{app} is using your microphone.",
                   "Heads up: your microphone is on for {app}."],
    "camera": ["{app} is using your camera.", "Smile! {app} has your camera on."],
    "drive_added": ["A new drive was plugged in: {name}. {space}",
                    "Hello, {name}! A new drive: {space}"],
    "drive_removed": ["{name} has been removed. Bye-bye!"],
}


def alert_line(condition: Condition, level: int, rng=random,
               culprit: Culprit | None = None) -> str:
    if condition.kind == "ram" and "app" in condition.values:
        return rng.choice(APP_MEMORY_LINES[min(level, 2)]).format(**condition.values)
    if culprit is not None and condition.kind in CULPRIT_LINES:
        if condition.severity == CRITICAL and level < 2:
            template = CULPRIT_CRITICAL_LINES[condition.kind]
        else:
            template = rng.choice(CULPRIT_LINES[condition.kind][min(level, 2)])
        return template.format(
            app=culprit.name, share=culprit.share,
            size=fmt_size(culprit.size or 0), **condition.values)
    if condition.severity == CRITICAL and level < 2:
        template = CRITICAL_LINES[condition.kind]
    elif condition.kind == "recycle" and not condition.values.get("by_size", True):
        template = rng.choice(BIN_ITEMS_LINES)
    else:
        template = rng.choice(WARNING_LINES[condition.kind][min(level, 2)])
    return template.format(**condition.values)


def fixed_line(kind: str, rng=random) -> str:
    return rng.choice(FIXED_LINES[kind])


def nudge_line(key: str, values: dict, rng=random) -> str:
    return rng.choice(NUDGE_LINES[key]).format(**values)


def time_of_day(hour: int) -> str:
    if 5 <= hour < 12:
        return "morning"
    if 12 <= hour < 17:
        return "afternoon"
    if 17 <= hour < 23:
        return "evening"
    return "night"


def greeting(hour: int, rng=random) -> str:
    return rng.choice(GREETINGS[time_of_day(hour)])


def chore_line(chore: str, values: dict, rng=random) -> str:
    return rng.choice(CHORE_LINES[chore]).format(**values)


def wake_line(rng=random) -> str:
    return rng.choice(WAKE_LINES)


def tickle_line(rng=random) -> str:
    return rng.choice(TICKLE_LINES)


def drop_line(kind: str, rng=random) -> str:
    return rng.choice(DROP_LINES[kind])


def hobby_line(hobby: str, rng=random) -> str:
    return rng.choice(HOBBY_LINES[hobby])


def weather_line(report, headline=None) -> str:
    """`report` is a weather.Report, `headline` an optional weather.Headline."""
    text = (f"{report.city} now: {report.temperature}°C and {report.sky}. "
            f"Today {report.low} to {report.high}°C")
    if report.rain_chance is not None:
        text += f", {report.rain_chance}% chance of rain"
    text += "."
    if report.events:
        text += f" Heads up: {', '.join(report.events[:3])}."
    if headline is not None:
        text += f"\nIn the news: {headline.title} ({headline.source})"
    return text


def notice_line(kind: str, values: dict, rng=random) -> str:
    key = values["device"] if kind == "media" else kind
    return rng.choice(NOTICE_LINES[key]).format(**values)


def karate_line(name: str, rng=random) -> str:
    return rng.choice(KARATE_LINES).format(name=name)


def welcome_back_line(rng=random) -> str:
    return rng.choice(WELCOME_BACK_LINES)


def pet_line(reaction: str, label: str = "", rng=random) -> str:
    return rng.choice(PET_LINES[reaction]).format(label=label)


def status_line(score: int, conditions: list[Condition], streak_days: int, rng=random) -> str:
    """What Buddy says when you click on them and nothing urgent is going on."""
    if conditions:
        return alert_line(conditions[0], 0, rng)
    if streak_days >= 7:
        return f"{streak_days} healthy days in a row! We make a great team."
    if score >= 88:
        return rng.choice([f"All good! Wellness {score}/100.", "I feel fantastic today!"])
    return f"Doing okay. Wellness {score}/100."
