# Sector Momentum + Gold

On the last NSE trading day of each month this repository ranks six sectors and gold, picks the winner's two best stocks (or gold), sends the changes to Telegram and updates the GitHub page. Every weekday evening it also updates prices, holdings and profit. It never places orders.

## One-time setup
1. **Settings > Pages > Source:** GitHub Actions.
2. **Settings > Secrets and variables > Actions > New repository secret**, twice:
   - `TELEGRAM_BOT_TOKEN`: from @BotFather
   - `TELEGRAM_CHAT_ID`: your chat ID (send your bot a message first)
   - Optional `CAPITAL`: a different starting amount for Telegram only
3. **Actions > Monthly momentum > Run workflow > test** to receive a trial message.

## Good to know
- The repository and page are public. The page follows a model portfolio of Rs 50,000 (`MODEL` in `strategy.py`). Telegram uses the same amount unless you add a `CAPITAL` secret.
- `CAPITAL` is the starting amount. Don't change it later: every quantity is worked out from it.
- Purchases are assumed at the first trading day's opening price, with estimated charges and no tax. Compare with your real holdings before trading.
- Data comes from Yahoo Finance, which is unofficial and can fail. A failed month is retried until the 5th.
- Sector members and the NSE holiday list are in `data/config.json`. Review members after the index changes in March and September, and add holidays each December.
