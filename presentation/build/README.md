# COD-Guard offline walkthrough

Open ../cod-guard-walkthrough.html directly in Chrome. The only file needed on the presentation computer is that HTML file. The original is ../cod-guard-original.html. No network, speakers or credentials are needed.

## Presenting

The 18 scenes have a combined speaking budget of 15 minutes. The timer shows the planned time from the start of the current scene. It does not advance slides. The optional topics and the separate merchant workspace are outside this budget.

- Use left and right arrows to navigate. Space pauses motion. R replays. S reveals the completed scene.
- Use N for speaker notes, M for the scene list, D for the topic library, A for the demo app and F for full screen. Escape closes a panel. Notes appear on the same display as the tour.
- In the Muse scene, wait for the proposed reply. Try Reject, review the draft again and approve. Approval sends a simulated message only.
- In the business example, move extra failed deliveries to 11 to see the initial PKR 3,750 benefit turn into a PKR 100 loss.
- Use the Finance menu in the sandbox to run the sample statement and historical audit. The reports are built with backend calculations on synthetic rows. Closing the demo discards session changes. It starts from its own queue and does not mirror the tour’s current step.
- With the operating system’s reduced motion preference enabled, scenes open in their final state.

## Rebuilding from the repository root

The build uses the portal’s installed Node dependencies, Python project dependencies and Pillow. It builds a dedicated Vite bundle in .venv/walkthrough-ui. The React app and production build are left alone.

```powershell
.\.venv\Scripts\python.exe -B presentation/build/build.py
$env:REHEARSE = '1'
node presentation/build/test.cjs
```

The test uses Chrome and playwright-core. Set PLAYWRIGHT_PATH to the local playwright-core directory if it is outside the Node module search path. REHEARSE adds normal-speed message playback to the offline checks.

The third-party views are scripted reconstructions. The portal uses the local React application with synthetic responses. Provider actions and real file processing are outside this sandbox. The figures in the evaluation scene come from docs/EVAL_REPORT.md. Recheck advertised competitor terms before presenting them as current.
