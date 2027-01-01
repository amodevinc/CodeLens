# CodeLens web app

See the [project guide](../README.md) for setup, API configuration and review workflows.

Use Node 24. Run `npm ci`, then `npm run dev` to start the Vite app. Run `npm run lint`, `npm test` and `npm run build` for the frontend checks.

Open [the replay](public/replay.html) directly in a browser to compare six saved reviews. The [Python replay](../backend/replay.py) generates its data, and the [tests](../backend/tests/test_model_reviews.py) check it against the engine. Choose **Review replay** in the app to use it without signing in.
