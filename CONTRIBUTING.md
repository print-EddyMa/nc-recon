# Contributing

Thank you. The things that help most, in order:

1. **Run a drill and tell us what got in the way.** You do not need to code. Open a "Drill report" issue.
2. **Fix something that would slow a crew down.** Small screens, no signal, gloves, bad light.
3. **Add a public data source** for your state. Open a "Data source" issue first.
4. **Better flood evidence.** Imagery alone did about as well as chance. If you know a signal that does better, we want to test it.

## Set up

`./run.sh` starts the app at http://127.0.0.1:8000. To change the web app with live reload:

```bash
cd web
npm install
echo "VITE_API_URL=http://127.0.0.1:8000" > .env.development.local
npm run dev
```

To run every check (Python tests, types, lint):

```bash
pipeline/.venv/bin/pip install -r pipeline/requirements-dev.txt
sh pipeline/scripts/test_all.sh
```

The tests need no internet and no models.

## Rules we hold to

- **No number without a source.** If something was not measured, say so. Never show a model's guess as a fact.
- **Write the pass mark down before you score.** Held-out data is scored once. The disasters behind the published count result, and the places marked `TEST`, are not for tuning.
- **Imagery says where to look. Visits decide the number.**
- **Nobody's home on display.** No addresses, photos or names of real people in issues, pull requests or screenshots. Use a drill.
- Plain words, sentence case, FEMA's five damage levels: No damage, Affected, Minor, Major, Destroyed.
- One screen, one job. A new button has to replace something or earn its place.

## Pull requests

Keep them small. Say what changes for the person using it and how you checked it. Add a test when you fix a bug.
Contributions are under the [Apache License 2.0](LICENSE).

Security problems go to [SECURITY.md](SECURITY.md), not to a public issue.
