# Budget for iPhone

The app's own screens (app/static) wrapped with Capacitor so they run as an iPhone app.

    cd mobile
    npm install            # Capacitor 9 needs Node 24 or later
    npm run build          # builds www/ from app/static
    npx cap sync ios       # copies www/ into the Xcode project in ios/ and links Capacitor
    npx cap open ios       # opens it in Xcode (or: npm run ios to run on a simulator or phone)

The Xcode project in ios/ is kept in git, so there's no need to run `npx cap add ios` again.

Until the on-phone data layer lands, the screens open but can't load data, because they still
look for the server's /api.
