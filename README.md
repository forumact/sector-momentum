# Sector Momentum + Gold

On the last NSE trading day of each month this repository ranks six sectors and gold, picks the winner's two best stocks (or gold), sends the changes to Telegram and updates the GitHub page. It never places orders.

## One-time setup
1. **Settings > Pages > Source:** GitHub Actions.
2. **Settings > Secrets and variables > Actions > New repository secret**, three times:
   - `TELEGRAM_BOT_TOKEN`: from @BotFather
   - `TELEGRAM_CHAT_ID`: your chat ID (send your bot a message first)
   - `CAPITAL`: starting amount in rupees, for example `100000`
3. **Actions > Monthly momentum > Run workflow > test** to receive a trial message.

## Good to know
- The repository is public. Amounts and quantities are sent only to Telegram.
- `CAPITAL` is the starting amount. Don't change it later: past quantities are worked out from it.
- Quantities follow a model portfolio before charges and tax. Compare them with your real holdings before trading.
- Data comes from Yahoo Finance, which is unofficial and can fail. A failed month is retried until the 5th.
- Sector members and the NSE holiday list are in `data/config.json`. Review members after the index changes in March and September, and add holidays each December.
