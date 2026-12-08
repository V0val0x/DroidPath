# ADR-003: Play Store distribution for the Companion

- Status: Accepted
- Date: 2026-12-08
- Related: [ADR-001](ADR-001-droidpath-companion-architecture.md),
  [Companion roadmap](../companion/roadmap.md), [Privacy policy](../PRIVACY.md)

## 1. Context

The Companion is an AccessibilityService app that reads the screen tree and
performs taps. Three distribution channels are available, and they sign with
different keys:

| Channel | Signing key | Requirement |
| --- | --- | --- |
| GitHub Releases and Obtainium | Release keystore held by the maintainer | None beyond a signed APK |
| F-Droid | F-Droid's own keys | Reproducible build from source on F-Droid's build server |
| Google Play | Play App Signing | Developer account, policy declarations, review |

An APK cannot be upgraded in place across channels because the signatures
differ. Switching channel means uninstalling, which deletes the app's private
data (recipes, schedules, the screen graph).

## 2. Constraints found in the audit

- **AccessibilityService policy.** Play requires a prominent in-app disclosure
  and a completed AccessibilityService API declaration form explaining each
  use. The use case (user-initiated automation of the user's own device) is a
  permitted one, but approval is a manual review.
- **Battery optimisation.** `REQUEST_IGNORE_BATTERY_OPTIMIZATIONS` is limited to
  a narrow list of app categories. The app used it and the lint audit flagged
  the violation. The permission has been removed; the app now opens the system
  battery settings instead.
- **Foreground service.** The daemon runs as a `specialUse` foreground service,
  which needs a declaration and review on Play.
- **Data safety form.** The app collects nothing, which makes the form simple,
  but it still has to be submitted with evidence.

## 3. Decision

The Companion is **not submitted to Google Play at this time**. It ships
through GitHub Releases and Obtainium, with F-Droid as the next channel.

Reasons:

1. Two of the three channels do not need an account or a review and are ready
   now.
2. The Play review depends on a developer account, a registration fee and keys
   that only the maintainer can provide.
3. Keeping the GitHub and Obtainium installs on one key keeps one upgrade path
   for existing users.

## 4. What a Play submission needs later

- A Play Console account and Play App Signing enrolment.
- In-app disclosure text and a link to `docs/PRIVACY.md`.
- The AccessibilityService API use declaration and the foreground service
  declaration.
- The Data safety form.
- A Play release track separate from the GitHub Releases track.

## 5. Consequences

- Users installing from GitHub Releases or Obtainium receive updates signed
  with the release keystore.
- Users installing from F-Droid receive updates signed by F-Droid and cannot
  switch to the release-keystore build without uninstalling.
- The compatibility matrix published with each release states which channels
  are active and that channels are not interchangeable.
