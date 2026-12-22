# Claude forecast bot

A bot for every Metaculus contest that pays bots (FutureEval, MiniBench, Market Pulse and others). Claude researches each question on the web and gives a probability or a range. No person is involved in any forecast.

## How it works
1. Every 20 minutes it looks up which running contests can pay a bot, joins new ones by itself, and lists the questions that need an answer. It handles yes/no, multiple choice, number and date questions, alone or in groups.
2. A team of five Claude Opus sessions works on it separately. Each starts from a different place: the deciding source, history, recent news, markets and experts, or the case against the obvious answer. MiniBench uses three.
3. A lead session lists what they disagree on, looks it up, and makes its own call. The lead counts for half, the team average for the other half. Yes/no answers stay between 2% and 98%. Number answers become a smooth curve with a 5% floor.
4. It posts the forecast and a private comment with the reasoning.

How often it answers depends on the contest:
- Bots-only contests and MiniBench: once per question.
- Contests that score the answer held at closing time: once early, then again in the last 5 hours.
- Contests that score every day: again every 3 to 21 days.

Urgent questions go first. Questions that stay open for weeks are done two at a time, and only while less than 40% of the Claude plan is used.

`data_server.py` gives Claude direct data feeds: live odds, market prices, FRED, official US weather, news and exact page text. `playbook.md` holds the prediction rules, read before every question. `market_math.py` works out price ranges from history. `curve.py` builds the answers the site accepts.

## Safety
- Sends nothing unless `LIVE` is `1`.
- Stops when the Claude plan is 92% used or when extra usage starts.
- Uses a smaller team once 60% of the plan is used.
- Claude gets web search, page reading and the read-only data feeds only, and never sees the Metaculus key.
- Logs never show a forecast.
- `practice` only uses the practice area. Looking at answers to contest questions before they are sent is against the rules.

## Settings
Secrets: `METACULUS_TOKEN`, `CLAUDE_CODE_OAUTH_TOKEN`, optional `ANTHROPIC_API_KEY` (used first).
Variables: `LIVE` (1 is on), `CONTESTS` (`auto`, or a fixed list such as `spring-futureeval-2027:main,minibench:mini`).
Environment: `every-20-minutes` with a 20-minute wait timer.

## Commands
`python bot.py check` · `python bot.py practice` · `python bot.py run` · `python bot.py missed` · `python -m unittest discover tests`

## Credits
Ideas from the MIT-licensed [claude_forecasting_auto](https://github.com/m-ad/claude_forecasting_auto) and [futureeval-bot](https://github.com/carlgauss7337/futureeval-bot).
