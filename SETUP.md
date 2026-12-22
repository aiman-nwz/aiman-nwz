# Setup

1. Create a **public** repo named exactly `aiman-nwz` and upload everything in this folder
   (including the hidden `.github` folder).
2. Add a square-ish photo of yourself as `assets/portrait.png`. A plain background works best —
   it gets removed automatically. No photo? It uses your GitHub avatar instead.
3. Go to **Actions → Build profile cards → Run workflow**. After ~30 seconds your profile shows
   your real numbers. It then refreshes itself every day.
4. Edit `config.json` any time to change your name, tagline, `git log` lines, stack or links.
   Saving it re-runs the build.
5. In `README.md`, replace `YOUR-LINKEDIN` and `YOUR-EMAIL`.

Tips
- Pin up to 4 repos on your profile — they appear in the `projects` card automatically.
- If the portrait keeps too much background, raise `portrait.background_threshold` (e.g. 70);
  if it eats your face, lower it.
- To count private-repo contributions, create a classic token with `read:user` and add it
  as a repo secret named `PROFILE_TOKEN`.
- Preview locally without a token: `python scripts/build.py --demo`
