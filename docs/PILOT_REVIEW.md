# Pilot review of the survey platform and ADHD questionnaire

Claude reviewed the committed v2.0.0 source. Codex reviewed that version, exercised the participant journey in Chromium at 360 px wide, and checked the local v2.1.0 changes against a disposable database.

## Survey platform

**Ready for a small private pilot. Public reporting of health subgroups needs another pass.** The collection flow supports retries, optional local drafts and backtracking. The results URL can be visited before submission and stays unpublished until the owner acts.

Claude identified a release blocker that the existing automated publication test demonstrates. The snapshot shows a total of six respondents, five in one category, and a suppressed count for the only remaining nonempty category. A reader can recover the sixth person's category by subtraction. Question denominators, crosstab totals and successive releases also need to be considered together. Before publishing health results, test the complete public payload against small synthetic examples, including whether visible totals or related tables disclose the hidden cells.

Two other limits affect interpretation. Review and publication combine authorized agent submissions with web submissions, so the owner should establish which represent real respondents before counting them. The seed upgrades an empty survey automatically. Analysis uses the current question definitions, so preserve version-specific exports and definitions if an instrument changes during collection.

### Participant walkthrough

1. **Open the invitation.** On a 360 × 800 English viewport, Start moved from about 2,000 px down the page to 696 px. The header fits and the privacy disclosure is keyboard-accessible before Start. [Opening screen](pilot-review/01-start.png)
2. **Describe ADHD experience.** People who report a diagnosis, suspect ADHD, or are undergoing assessment can choose a pattern. Required progress counts exclude optional health questions. [ADHD pattern](pilot-review/02-question.png)
3. **Compare medication situations.** Each directional option states when the medication felt active. Changing an earlier answer to “I didn’t use AI for technical tasks” hides the comparison and clears its answer. [Medication question](pilot-review/03-question.png)
4. **Submit.** Missing required answers move keyboard focus to the first invalid question. A successful submission to the disposable database displayed the saved confirmation. [Confirmation](pilot-review/04-saved.png)
5. **Check results.** The unpublished screen explains when a summary will be available and offers a permanent link. [Results status](pilot-review/05-results.png)

## ADHD questionnaire

**Ready to try with respondents.** Keep overall AI sentiment as the primary item. It admits a person who has never used AI, separates an unformed opinion from the midpoint, and lets a respondent dislike AI overall while reporting that it helped on a particular task. The long benefits and concerns lists are the place to look for fatigue during the pilot.

Claude highlighted the ambiguity of recalling a clinical label and suggested keeping that meaning if the study needs the assessed presentation. The author wants people's own descriptions. The revised question therefore accepts either basis, offers an alternative description without requiring a health write-in, and uses a new ID. The status item records reported diagnosis separately.

Keep the medication question exploratory. Claude suggested splitting eligibility from the comparison. Codex kept one optional item for the pilot, with a non-comparison answer and a separate answer for being unable to tell when medication felt active. Time of day and the kind of coding task can also change someone's interest. A later report should describe what respondents remember, with a denominator for those who could compare.

Ask 4–8 pilot participants to time the survey. Ask what “both” meant in the pattern question, and “When did this person want to use AI more?” after showing a directional medication answer. Include someone who only used AI for coding in one situation. If people reverse the direction or mostly cannot compare, simplify or drop the item before broader recruitment. Fluent-speaker review, physical-device testing, and a screen-reader session remain outstanding.
