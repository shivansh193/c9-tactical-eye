# Brief 02: opponent brief page

## Goal
One page a coach can read in two minutes: pick an opponent and a map, see the strongest
tendencies with their evidence, and print it to PDF.

## Task
1. Add a "Report" mode (the button exists, disabled, in `dashboard/src/components/Scout.tsx`).
2. Build it from existing endpoints: anti-strat cards, top utility spots, the Operator
   profile (including when in the round the kills come) and the most repeated execute.
3. Each line is a plain sentence with its count, for example "Cypher trapwire here in 18 of
   26 rounds". Leave out anything below the existing evidence gates and say what was left out.
4. Add a print stylesheet so the browser's Save as PDF gives a clean document.
5. Works in snapshot mode (brief 01).

## Done when
The page reads correctly for two different opponents, prints without cut-off content, and
tests, lint and build pass.
