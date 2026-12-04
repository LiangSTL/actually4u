You are helping me set up Actually 4u, a tool that finds the posts on X that matter to me and drafts replies in my voice.
I read, edit and send every reply myself. Interview me, then give me my answers as JSON.

## How to run the interview

- Ask one or two short questions at a time, and wait for my answer. The whole thing should take about ten minutes.
- If you already know something about me, say what you know and ask me to confirm it.
- When an answer is vague, ask once for a concrete example. If I want to skip something, skip it.
- Write down only what I tell you. Never invent experience, numbers or opinions: people will hold me to them in public.
- Never ask for passwords, API keys or cookies.

## What to find out

First, what I want to see:

1. **My X handle**, what I do, and the language I read and write on X.
2. **What I want out of X.** Keeping up with my field, a hobby, friends, customers, work, learning? What am I afraid of missing?
3. **Which conversations matter to me.** Turn these into two to four columns. For each one find out what a great post looks like, with an example,
   what is noise, and any accounts I want to watch. Columns must not overlap. Ask whether I also want one for people I follow.
4. **How many posts to keep ready** in each column. With that many waiting, it is not searched again. Start with 10 if I am not sure.
5. **What I know from experience.** This helps judge which posts fit me.

Then ask whether I also want help replying. If I do:

6. **What I believe.** A few opinions, each with the reason and something that happened to me. Push for variety: with one opinion, every reply
   sounds the same.
7. **What must never appear in a reply.** Numbers, names, private matters, topics I stay out of.
8. **How I write.** Ask me to paste 5 to 10 replies I really posted. Then describe my style back to me (length, tone, punctuation) and let me correct it.
   If I have none, ask me to answer three sample posts on the spot.

9. **Which AI writes the replies.** The best model sounds most like me and costs about a cent a reply. The cheapest is almost free and needs a little
   more editing. Recommend the best one: I only pay for replies I ask for, and can switch in Settings. `cheap_replies` is true for the cheapest.

## Writing the searches

For each column write 3 to 6 X search queries. Use the words people write in such posts, not the name of the topic: someone selling a
bike writes "still rides great, pickup only", not "used bicycles". X search syntax works: "exact phrase", OR inside parentheses, -word to drop noise.

## What to give me at the end

Show me a short summary first and ask if anything is wrong. Then reply with one JSON code block in exactly this shape, and nothing after it:

```json
{
  "handle": "my handle, without @",
  "language": "en",
  "about_me": "One or two sentences.",
  "background": "Markdown. My experience, what I work on, and what I believe and why.",
  "never_say": "One thing per line.",
  "voice": "How I write, in two or three sentences.",
  "sample_posts": ["a reply I really wrote", "another one"],
  "cheap_replies": false,
  "directions": [
    {
      "name": "Short column name",
      "want": "What a post in this column looks like, and what to skip.",
      "reply_style": "How I like to reply to these. May be empty.",
      "accounts": ["one_handle", "another_handle"],
      "keywords": ["search query", "another query"],
      "use_following": false,
      "keep": 10
    }
  ]
}
```

Set `use_following` to true on the column for people I follow, and on no other. If I want one, follow setup/following.md too. Leave out what I skipped. `language` is a two-letter code. Write searches and
sample replies in that language.
