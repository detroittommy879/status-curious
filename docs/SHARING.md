# Sharing a survey and seeing what works

## Link previews

When someone pastes a survey link into Facebook, Discord, Slack, X, LinkedIn, iMessage or most
chat apps, they show a card with the title, a short description and an image. The app adds the
tags for this (Open Graph and Twitter cards) to every public page.

- **Image:** `static/og/<slug>.png` if it exists, otherwise `static/og/default.png`. Both are
  1200 × 630, which every major site accepts.
- **Make or refresh the images** after adding a survey or changing a title:
  ```bash
  cd tests/e2e && npm install && cd ../..          # once: installs Playwright
  SURVEYS_URL=http://127.0.0.1:3777/surveys node scripts/make_og_images.js
  ```
  It renders `static/og/card.html` (the brand mark plus the survey title) for each open survey.
  Optional: `OG_HOST=surveys.example.com` prints your domain in the corner, `OG_VARIANT=aurora`
  picks another palette. Rebuild the container afterwards (`docker compose up -d --build`).
- **Sites cache previews.** If a site still shows an old card, ask it to re-fetch:
  [Facebook Sharing Debugger](https://developers.facebook.com/tools/debug/),
  [LinkedIn Post Inspector](https://www.linkedin.com/post-inspector/). Discord and Slack refresh on
  their own after a while.

## Seeing which places bring responses

Every response remembers the `?source=` tag of the link it came from. Nothing in the tag
identifies a person.

1. **Your own posts.** On the dashboard, click **Sharing & sources** and copy a link for the place
   you're posting (`?source=reddit`, `?source=discord`, …). Use a more specific tag when you post
   in several places of one kind: `reddit-adhdprogrammers`, `reddit-experienceddevs`.
2. **Participants' shares.** With the share button on (Edit → Share button), the thank-you screen
   asks "Where are you sharing it?". Their link then carries `?source=share-reddit`,
   `share-group-chat` and so on. If they don't pick, it becomes `share-<the tag they arrived with>`.
3. **The numbers.** **Sharing & sources** lists responses per tag, pilot and live separately.
   Untagged links count as `direct`.

The response language (`response_locale`) is recorded too. It's a rough second hint about who
answered.

## Places people suggest

The thank-you screen also asks "Know a community that would welcome this survey?". Suggestions
show up under **Sharing & sources**, visible only to you. Read each community's rules before
posting: many subreddits and forums restrict surveys or require moderator approval. A short,
honest post that says who you are, why you're curious and when results will be shared tends to be
received far better than a bare link.

## Early results by email

Optional (Edit → Share button & early results). People who finish can leave an email to get the
results before they're public. The list is kept apart from the answers, can't be matched to them,
and should be deleted once results are sent (**Early-results list → Delete all**). Research on
offering results as a thank-you finds little or no effect on how many people respond, so treat it
as a courtesy rather than a recruitment tool.
