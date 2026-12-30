# Posting to LinkedIn

What LinkedIn's own pages said on 30 December 2026. Nothing was posted or signed in to, so the steps below still have to be tried in part 5.

## What each person must set up

1. A LinkedIn Page to attach the app to. LinkedIn's help says one is required, but another help page mentions a default page for individual developers. Try this first in part 5.
2. A developer app, with a name, a logo and the address of a privacy policy.
3. The product "Share on LinkedIn", which gives permission to post as yourself (`w_member_social`).
4. The product "Sign In with LinkedIn using OpenID Connect", because a post must name its author by an id that only this sign-in returns.
5. The return address of our app, which must match exactly. LinkedIn's examples use HTTPS. Whether it accepts an address on your own computer still has to be tried.

## Rules that shape the product

| Rule | What we do |
|---|---|
| Access lasts 60 days | Warn a week before it ends, then ask to connect again |
| Automatic renewal is only for approved marketing partners | Do not promise it |
| 150 requests a day for each person | Far more than we need, so no waiting line is needed |
| A post is created with one request and the reply holds its id | Save the id. If there is no clear reply, ask the person to look at their profile and never send it again by ourselves |
| Images are registered and uploaded before the post | Leave images for version 2 |
| LinkedIn describes an older way (`/v2/ugcPosts`) for personal apps and calls the newer Posts API its replacement | Keep the call in one small function so it can be swapped |

## What this means

The setup is long for someone who only wants to post. Copying the text and opening LinkedIn stays the main way, and direct posting is an extra.

## Pages read

- [Share on LinkedIn](https://learn.microsoft.com/en-us/linkedin/consumer/integrations/self-serve/share-on-linkedin)
- [Sign in](https://learn.microsoft.com/en-us/linkedin/shared/authentication/authorization-code-flow) and [who the person is](https://learn.microsoft.com/en-us/linkedin/consumer/integrations/self-serve/sign-in-with-linkedin-v2)
- [Automatic renewal](https://learn.microsoft.com/en-us/linkedin/shared/authentication/programmatic-refresh-tokens)
- [The newer Posts API replaces the older one](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/ugc-post-api)
- [Create an app](https://www.linkedin.com/help/linkedin/answer/a1667239) and [attach it to a Page](https://www.linkedin.com/help/linkedin/answer/a548360)
