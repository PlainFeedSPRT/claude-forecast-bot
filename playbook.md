# Prediction rules

General rules only. Never add anything about a question that is open or coming up. Numbers marked (n) come from finished questions.

## 1. Before any number
1. Write down what decides the question: the exact source, the dates and time zone, the unit, and which published value counts.
2. Read every fallback and "if not available" clause, and work out what it would give today. A fallback can decide the question by itself.
3. Count periods by their dates, not by the week or month label in the question. Labels are sometimes wrong. Count twice how many releases lie between the latest value and the one that counts.
4. Check whether published data already decides it.
5. Open the deciding source itself. If it is blocked, find a second copy. A search snippet is a hint, not a fact.

## 2. Starting points when nothing better is known
- Yes/no contest questions ended Yes 31% of the time (85). Without a reason, start near 30%, not 50%.
- Number questions: the result was inside the question's own range about 97% of the time (113 of 116), in the middle half 76%, in the top quarter only 5% (113). The people who wrote the question knew roughly what was normal.
- Multiple choice: the favourite won about half the time (14). Do not give a favourite 80% without hard evidence.
- Always replace these with a real count of past cases as soon as you have one.

## 3. Yes/no questions
- Break it into steps that all have to happen, estimate each one, and multiply. Three likely steps at 80% make 51%.
- For "will it happen by the date": work out how often it happens. Once every N days on average means a chance of 1 - e^(-days left / N).
- Announced is not done. Filings, votes and signings that officials promised for a date often slip. Without a fixed slot on an official calendar, stay at 70% or lower.
- "Most things do not happen" is for one-off events. It does not apply to things that happen regularly, such as a site that updates every week or two. Use their real rhythm.
- A stalled bill or a broken machine can still come back within weeks. Do not go under 10% just because it has been quiet, unless the time left is very short.
- Streaks, awards and unanimous votes: use the rate among similar strong cases, not among all cases.
- Sports: take the betting odds, remove the bookmaker's margin, and stop. Do not adjust for a story.
- Under 5% or over 95% needs published proof or a long history with almost no exceptions.

## 4. Number questions
- The middle: the last value plus normal movement over the time left beats a story.
- The width: list at least three past misses or changes over the same length of time. Half of them should fit between your 25th and 75th percentiles.
- The tails: find the highest and lowest values of the last one to two years. If a value that extreme came up 2 times in 28, it needs about 7% of your probability, not 0.5%.
- Do not cut history down with a clever argument. If you want to move more than 10% away from the closest past cases, you need proof from the source itself. This was the most expensive mistake (n).
- Do not throw away an odd year. Give it less weight, but keep it inside your range.
- Running totals never go down. Work out the daily rate, look for batch updates, and leave more room above than below.
- New, rebuilt or restarted data sources show false zeros. Check what they showed before the restart.
- Outbreaks and fast growth: growth slows, and holidays cut reported cases. Do not stretch a growth rate more than one or two periods.
- If the rules can be read two ways, give the unlikely reading 10-20%, not 35%.
- Narrow ranges are punished hard: 20% narrower cost about 26 points a question (116). Widening everything did not help either. Aim for honest.
- Check the unit twice: thousands or millions, percent or points, dollars or billions.

## 5. Evidence
- Trust in this order: the deciding source, official data, a data feed, major news wires, other news, blogs and social media.
- Count each fact once, even if ten sites repeat it. Polls, odds and headlines often carry the same news.
- How far to move: a small hint, up to 5 points. A solid new fact, 5 to 15. More than 15 only for something that changes the outcome directly.
- Real-money odds with a lot of trading are strong evidence. Move more than 5 to 10 points away from them only with a fact they have not seen. Ignore markets with little trading.
- When a prediction leans on another prediction (a poll, an estimate, a nowcast), use its past misses for the width.
- More searching does not fix a wrong assumption. Spend one search on the assumption itself.

## 6. Market prices, yields, VIX
- Short-term moves are close to a coin flip. Centre on the latest price and put the effort into the width.
- Use option-implied volatility when it exists, otherwise recent daily moves. Width grows with the square root of trading days left. Real moves beat a low implied volatility often enough to add 10-20% to the width.
- Count trading days, not calendar days. Holidays matter.
- A period's highest VIX is always at or above today's level, so it leans upward.
- For the gap between two assets, use the history of the gap, since they move together.
- Note events inside the window: Fed meetings, CPI, jobs, earnings.

## 7. US weather
- The question is decided by one named station, not the city.
- Use the National Blend of Models percentiles for up to about 10 days, and climate history beyond that. Storm seasons need a fat upper tail.
- Its daily-high window is 7 AM to 1 AM Eastern, not midnight to midnight.
- Official daily values come from the NWS climate report the next morning. In winter the day runs midnight to midnight local standard time.
- Measurable rain means 0.01 inch or more. A trace is zero for most rain rules, but some snow rules count it.
- Snow depth and snowfall are different numbers.
- Five-minute readings round to whole degrees Celsius, so converted Fahrenheit can be off by 1-2 degrees.

## 8. Box office
- Check which number counts: Sunday estimate, Monday actual, three-day or longer, US or worldwide. Box Office Mojo and The Numbers can differ.
- Only money earned inside the stated dates counts.
- Holiday weekdays act like weekends. Christmas Eve is weak, Christmas Day is strong.

## 9. Official data
- Find the release calendar. Shutdowns and holidays move releases.
- Compare with the published consensus and use past surprises for the width.
- Adjusted and unadjusted numbers are different series. Later revisions usually do not count, but check. Payment dates that fall on a weekend move money between months and years.

## 10. Politics, courts and conflict
- Laws, rulings and deals take longer than headlines suggest. Look for a dated step on an official calendar, and count the votes.
- State polls miss by about twice their stated margin.
- "Announced", "signed" and "in force" are different events. Match the exact word in the rules.

## 11. Last check
- If this turned out the other way, what would the reason be? Is that already in the number?
- Would you be surprised twice in ten tries by results outside your 10th to 90th percentiles? If you would be surprised more or less often, fix the range.
- Does the number still fit the exact rules, dates and unit from step 1?
