![ZoomerSpan: a textbook page turning into manga panels](./assets/hero.svg)

# ZoomerSpan

**Turn textbooks into adventures.**

An AI-powered platform that transforms textbook chapters and lecture material into manga / manhwa-style stories, built for [UN SDG 4: Quality Education](https://sdgs.un.org/goals/goal4).

> **Status:** Task 3 visual engine is implemented; other application modules are being integrated.

## Run the visual engine

See [visual-engine setup and integration](backend/app/visuals/README.md). Offline demo:

```sh
pip install -r backend/app/visuals/requirements.txt
python -m backend.app.visuals.demo
```

## The problem

Traditional learning material often struggles to hold attention, especially for people who find text-heavy formats hard going. Yet the same person can read 300 chapters of a manga in a few days, pulled along by story, visuals and curiosity.

**What if learning worked the same way?** The goal is to make people curious enough to learn voluntarily rather than forcing them to study.

## How it works

1. **Upload** a textbook chapter or lecture material.
2. **Extract** the key concepts, definitions and the order they depend on each other.
3. **Script** a story: recurring characters, meaningful dialogue, real-world examples, with the concepts driving the plot.
4. **Draw** it as manga pages or a vertical-scroll manhwa.
5. **Check** understanding with interactive questions along the way.

## Planned features

- **Recurring characters** that carry across chapters
- **Genres by interest:** pick the kind of story you want to learn through
- **Personalized storylines** that adapt to the learner
- **Interactive questions** woven into the narrative

## First milestone (proposed)

One chapter in, one short comic out:

- [ ] Upload a single chapter (PDF or text)
- [ ] Produce a concept list the user can review
- [ ] Generate a script and a few pages with two consistent characters
- [ ] End with a short quiz
- [ ] Compare comprehension and one-week recall against reading the original text

## What we hope to improve

Engagement, accessibility, comprehension and long-term retention. These are hypotheses to test with real learners, not proven results.

## Open questions

| Area | Question |
|---|---|
| Accuracy | How do we catch facts the model distorts or invents for the sake of the story? Can every concept be traced back to its source page? |
| Learning value | Does the story aid learning, or distract from it? How much narrative is too much? |
| Consistency | How do characters and art style stay stable across many panels and chapters? |
| Copyright | What may users upload, and can generated adaptations be shared? |
| Accessibility | Comics are visual: how do we serve screen-reader, low-vision and dyslexic users? |
| Cost and speed | Image generation per chapter is expensive and slow. What can be cached, reused or generated on demand? |
| Privacy and safety | If minors use it, what data do we keep and how is content moderated? |

## AI agents

Setup and integration: [backend/app/agents](backend/app/agents/README.md).
