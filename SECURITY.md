# Security

Please report problems privately: on this repository's **Security** tab, choose **Report a vulnerability**.
Do not open a public issue. Only the latest version on `main` gets fixes.

If you run this yourself:

- `.env` holds your keys. Anyone who has them can spend your money.
- Anyone with `APP_PASSWORD` can read your queue and settings and spend your model credits. Make it long and random.
- Changing `APP_PASSWORD` signs out every device.
