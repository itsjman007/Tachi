"""What every part does, in plain words. The names are the ones the bot itself uses."""

ANYWHERE = "Anywhere in the game. The bot goes to the village (home screen) by itself first."
LOOPS = "Keeps going until you press Cancel."
ONCE = "Runs once, then stops by itself."
NOGEMS = "No gems."


def F(title, what, time_, spend=NOGEMS, start=ANYWHERE, ends=ONCE, tips=""):
    return {"title": title, "what": what, "time": time_, "spend": spend, "start": start, "ends": ends, "tips": tips}


# ------------------------------------------------------------------ the daily parts, by their names in bot.py
STEPS = {
    "recharge": F("Recharge freebies", "Opens Recharge and takes the free gift in Daily Pack, Development Pack and Weekly Pack.", "under 1 min",
                  tips="Only the Free buttons are pressed, never a pack with a real-money price."),
    "benefits": F("Benefits", "Daily Sign-In, the ninja treasure in Custom Deluxe Gift, and the Sign-In Fund claim.", "under 1 min"),
    "cumrecharge": F("Cumulative Recharge treasure", "Claims the free ninja treasure on Daily 1st Recharge.", "under 1 min"),
    "trials2": F("Path of Trials", "Buys the Special Offer, signs in, does each task through its Go button (Ninja's Path, Cultivation Trip, recruiting, "
                 "friendship points, Renegade Challenge, Market, Ninja Training), claims the finished tasks and then the milestone rewards.", "about 2 to 10 min",
                 "Gems for the special offer, Sweep All and Market items, each only if you turned it on in Settings. Gold in the Market. Recruit tickets.",
                 tips="Skipped when its icon has no red mark, because then everything there is already claimed."),
    "value": F("Value Event", "Fortune Voucher treasure, the free Special Pack, then Lovebird Paradise: the free pack and the packs that cost gems.", "under 2 min",
               "Gems for the Lovebird packs, only if you turned them on in Settings: up to 2,000 a day."),
    "autoplay": F("Autoplay Earnings", "Claims what your ninjas earned while you were away (the hourglass, bottom left).", "under 1 min"),
    "quickauto": F("Quick Autoplay", "The toad next to the hourglass: the free claim, then the claims that cost gems, until none are left.", "under 1 min",
                   "The first claim is free. More claims cost gems, only if you turned them on in Settings."),
    "stage": F("Stage reward", "Claims the stage reward on the right side of the home screen when it is ready.", "a few seconds"),
    "tasks2": F("Tasks", "Claims finished daily tasks, does the unfinished ones it knows (dispatch, Ninja Corps mine, refining gear and so on), "
                "claims again and opens the activity chest.", "about 1 to 5 min", "Refining stones for Sasuke's gear. Gold, and gems only for what you turned on in Settings.",
                tips="A task it cannot do is written in the log. Upgrading a ninja is left to you."),
    "village2": F("Ninja Village", "Sign-in, gifts, gold donations to Tech and Settlement, the Rogue Ninja Invasion battles, and one item from each Renegade Hub.", "about 1 to 5 min",
                  "Gold for the donations (roughly 500K to 700K each at your level). The donation that costs gems is never pressed.",
                  tips="You choose what to take from the Renegade Hub, and in which order, in Settings > Village."),
    "adventure2": F("Realm Adventure", "Lost Tower reward, the Renegade treasure if it has a red mark, and one minute of Call of the Wind.", "about 1 to 2 min"),
    "ranked2": F("Ranked battles", "Uses all of today's Ranked attempts, skipping each fight, then claims the rewards.", "about 5 min for 30 fights",
                 tips="Untick everything else to run only Ranked."),
    # ---- single parts and older versions
    "signin": F("Sign-in only", "Benefits page: Daily Sign-In and the Sign-In Fund.", "under 1 min", tips="Benefits (above) does this and more."),
    "friends": F("Friendship points", "Friends > Quick Claim: collects and sends friendship points.", "under 1 min"),
    "village": F("Village sign-in and gifts", "Only the Ninja Village sign-in and free gifts, without donations or battles.", "under 1 min", tips="Ninja Village (above) does this and more."),
    "ninjawar": F("Great Ninja War", "Opens the war map, collects exploration, then sends troops to a renegade and to a mine to gather.", "about 1 to 3 min", "Troop stamina."),
    "dispatch": F("Task Dispatch", "Sends ninjas on dispatch tasks with Quick Select and Dispatch.", "under 1 min"),
    "recruit": F("Recruiting", "Up to 30 recruits, in tens, with the tickets you have (Advanced and Elemental), then 3 friendship recruits.", "about 1 to 2 min",
                 "Recruit tickets and friendship points. It never buys tickets."),
    "exam": F("Mid-Ninja Exam", "One free challenge in the Mid-Ninja Exam.", "under 1 min"),
    "renegade": F("Renegade Challenge", "Challenge and Skip, then a treasure on the Rankings page.", "about 1 min"),
    "wind": F("Call of the Wind", "Clears floors in Call of the Wind until today's five are done.", "a few min"),
    "assault": F("Renegade Assault", "Uses today's attempts on the village's Renegade Assault page with Challenge (never Sweep).", "a few min",
                 tips="Ninja Village (above) also does these battles."),
    "market": F("Market", "Buys everything priced in gold, then cheap gem items if you allow them, using your free refills, until your number is reached.", "about 1 to 2 min",
                "Gold, and gems only if you turned them on in Settings."),
    "ranked": F("Ranked battles (older version)", "The same Ranked fights at a slower pace.", "longer than Ranked battles", tips="Use Ranked battles (above) unless it gives trouble."),
    "gear": F("Refine Sasuke's gear", "Refines Sasuke's lowest gear piece once. Nothing else in gear is pressed.", "under 1 min", "Refining stones."),
    "modes": F("Adventure red marks", "Opens each Adventure mode with a red mark, starts a fight and leaves, which is enough for the mark to count.", "a few min", "The mode's own free attempts."),
    "story": F("Ninja's Path, one fight", "Starts one Ninja's Path fight and leaves it running in the background.", "under 1 min"),
    "tower": F("Cultivation Trip, one fight", "Starts one Cultivation Trip fight and leaves again, enough for the daily task.", "under 1 min"),
    "event": F("Ninjutsu Pass event", "Free pack, sign-in gift, and the claims of the Ninjutsu Pass event.", "about 1 min", tips="Skipped when the event is not running. The paid pass is never bought."),
    "trials": F("Path of Trials (older version)", "Special Offer, finished tasks and milestones on every open Day tab.", "about 2 to 5 min",
                "Gems for the special offer and for training, only if you turned them on in Settings.", tips="Use Path of Trials (above) unless it gives trouble."),
    "tasks": F("Tasks (older version)", "Claims finished tasks, tries what is left, and claims again.", "about 1 to 5 min", "The same kind of items as Tasks.", tips="Use Tasks (above) unless it gives trouble."),
    "badges": F("Red mark sweep", "Taps each icon with a red mark on the home screen once and claims what is free inside.", "a few min",
                tips="Shops and draw pages are left alone. This is the least predictable part, so keep an eye on it."),
    "carnival": F("Garden Carnival draws", "Uses all your Garden Carnival event tickets, one draw at a time.", "a few min", "All your event tickets.",
                  tips="Only works while that event is running."),
}

# ------------------------------------------------------------------ the other modes: name in bot.py ("" = plain "python bot.py")
BLIND = "It repeats fixed taps without checking the screen, so start on the right one, and don't leave that screen while it runs."
SAFE = "It only taps on screens it recognises."
LOOP_MODES = [
    ("all", F("Whole day", "Your ticked dailies, then story for the time you set, then the Cultivation Tower with the world boss at your times.", "the whole day",
              "The same as your dailies together.", ends=LOOPS, tips="Your daily ticks don't matter here: all 12 parts are done.")),
    ("tower", F("Cultivation Tower + world boss", "Keeps tapping your \"infinity\" setup in the tower all day and night. At your boss times it goes to the "
           "world boss, then returns to the tower.", "until you stop it", start="Inside a Cultivation Tower battle that is already running.", ends=LOOPS, tips=BLIND)),
    ("tworld", F("Tsukuyomi World", "Fights over and over and picks a bonus after each win: the ones you want first, otherwise a refresh, otherwise the most ATK. "
                 "You choose them in Settings.", "until you stop it", "The free bonus refreshes, 4 each time.",
                 start="The Tsukuyomi World main screen, with the three Challenge buttons.", ends=LOOPS, tips=SAFE)),
    ("lost", F("Lost Tower", "Climbs the Lost Tower: checks the Tailed Beast, challenges, skips the fight or taps the heroes, claims, repeats.", "until you stop it",
               start="The Lost Tower screen, where you see Challenge.", ends=LOOPS, tips=SAFE)),
    ("blood", F("Blood Clash", "Challenge, Confirm, taps the 5 heroes during the fight, then goes on after a win or tries again after a loss.", "until you stop it",
                start="The first Blood Clash screen.", ends=LOOPS, tips=SAFE + " Set your team yourself first.")),
    ("weekly", F("Weekly Assault", "Challenge, Confirm, hero taps during the fight, then the next one.", "until you stop it",
                 start="The first Weekly Assault screen.", ends=LOOPS, tips=SAFE)),
    ("story", F("Story (Ninja's Path / Heavenly Bridge)", "Keeps playing the story with your \"story\" setup and closes the special offer when it pops up. Stops when you press Cancel.", "until you stop it",
                start="The village (home screen).", ends=LOOPS, tips=BLIND)),
    ("test", F("World boss, once now", "Leaves the tower, goes to Leaf Village Defense, plays your \"WB\" setup for the seconds you set, then goes back to the tower.",
               "the seconds you choose, plus about 1 min", start="Inside a Cultivation Tower battle that is already running.",
               tips="Try 20 seconds first to check that it finds its way.")),
]
TOOL_MODES = [
    ("check", F("Check screen size", "Shows the emulator's screen size and rotation. Use it when taps land in the wrong place.", "a few seconds", start="Any screen. MuMu must be open.", tips="Presses nothing.")),
    ("ocr", F("Test the text reader", "Lists the words the bot can read on the current screen.", "a few seconds", start="Any screen with text.", tips="Presses nothing. If the list is empty, the dailies won't work.")),
    ("popup", F("Is the special offer showing?", "Says whether the special-offer pop-up is on the screen.", "a few seconds", start="Any screen.", tips="Presses nothing.")),
    ("popup-test", F("Test closing the special offer", "Waits up to 90 seconds for the special offer, then closes it and says if that worked.", "up to 90 s", start="A screen where the offer is about to pop up.")),
    ("bonus", F("Test a Tsukuyomi bonus pick", "Reads the three bonus cards and says which one it would take.", "a few seconds", start="A Tsukuyomi World Select Bonus screen.", tips="Presses nothing.")),
    ("beast", F("Test the Tailed Beast pick", "Selects Bubble Technique as the Tailed Beast.", "a few seconds", start="The Pre-Battle screen, the one with the Challenge button.", tips="Never presses Challenge.")),
    ("touches", F("Show tap dots", "Shows a dot and the position in MuMu wherever a tap lands.", "a second", start="Any screen.", tips="Turn it off again with Hide tap dots.")),
    ("touches-off", F("Hide tap dots", "Turns the tap dots off again.", "a second", start="Any screen.")),
    ("tap", F("One tap", "Sends one tap to the position you set (0 to 1920 across, 0 to 1080 down).", "a second", "Whatever that button does in the game, so check the position first.", start="The screen you want to tap on.")),
    ("diag", F("Tap test", "Long-presses 5 spots, to see which taps reach the game.", "about 20 s", start="A screen where taps do no harm, with Show tap dots on.")),
]


MINUTES = {"recharge": 0.7, "benefits": 0.6, "cumrecharge": 0.3, "trials2": 2.6, "value": 0.6, "autoplay": 0.3, "quickauto": 0.4, "stage": 0.1, "tasks2": 5, "village2": 4, "adventure2": 1.5,
           "ranked2": 5}                            # measured on Jman's PC; everything else counts as 2
GEMS = {"trials2": ("gems_trials", "gems_sweep", "gems_market"), "value": ("gems_lovebird",), "quickauto": ("gems_quickauto",), "market": ("gems_market",), "tasks2": ("gems_market", "gems_sweep"),
        "trials": ("gems_trials", "gems_sweep"), "tasks": ("gems_market", "gems_sweep")}
OPTIONS = {"test": [("Seconds at the boss", 20, 1, 7200)], "tap": [("Across (X)", 960, 0, 1920), ("Down (Y)", 540, 0, 1080)]}

# what went wrong, in plain words: (title, what to do)
ERRORS = {
    "no_mumu": ("MuMu Player was not found", "Install MuMu Player, or choose its adb.exe in Settings > App."),
    "not_connected": ("The app could not connect to MuMu", "Open MuMu and wait until Android has started. If it is open, choose your player again in Settings > App."),
    "mumu_silent": ("MuMu stopped answering", "Restart MuMu and the game, then run it again."),
    "no_home": ("The bot could not get to the village", "Go to the village (home screen) in the game yourself, then run it again."),
    "no_picture": ("MuMu gave no picture of its screen", "Restart MuMu, then try again."),
    "already_running": ("The bot is already running", "Let the other run finish or stop it, then try again. In a terminal window you stop it with Ctrl+C."),
    "routine_missing": ("That tap routine is missing", "Open Custom events and check that it is there and has taps."),
    "wrong_screen": ("The game is on another screen", "Open the screen you recorded on, then run it again. If the screen just looks different today, turn off the screen check for this routine."),
    "gem_drop": ("Stopped: gems dropped too much", "Look in the game what was bought. You set this limit in Settings > Gems and gold."),
    "game_not_ready": ("The game did not finish loading", "Open the game yourself, go to the village, then run it again."),
    "game_left": ("The game kept going to the background", "Tachi stopped so that it taps nothing outside the game. Open the game, close other apps in MuMu, then run it again."),
    "game_gone": ("The game could not be opened", "Open the game in MuMu yourself, go to the village, then run it again."),
    "game_closed": ("The game closed during a fight", "Open the game again and go to the screen this starts from, then run it again."),
    "no_touch": ("Taps cannot be recorded here", "Restart MuMu and try again. You can also add the taps by hand."),
    "crash": ("Something unexpected went wrong", "Press Report a problem and send the file to Jman."),
}


def error(code, text=""):
    title, help_ = ERRORS.get(code, ("The run stopped", text or "Look at the last lines of the log."))
    return title, help_
