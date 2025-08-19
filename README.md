🚀 Algorithmic Trading Bot – KuCoin (Cross Margin)
📖 Overview

This project is an advanced trading bot designed to execute automated strategies on KuCoin Exchange.
It is specifically built for cross-margin trading, leveraging advanced technical indicators, dynamic order management (multi-level Take Profit / adaptive Stop-Loss), and real-time monitoring.

⚠️ The full source code is not publicly available for security reasons. This repository provides an overview of the bot’s design, features, and architecture for demonstration purposes.

🛠 Tech Stack

Python – Core automation and trading logic

KuCoin API – Market data & trade execution

Pandas & NumPy – Market data processing

pandas-ta / TA-Lib – Advanced technical indicators

PostgreSQL – Trade storage & synchronization

WebSockets – Real-time market updates

Telegram API – Live trade notifications

🔑 Key Features

✅ Automatic signal detection using advanced indicators
✅ Intelligent order execution (Market, Limit, Stop-Loss)
✅ Multi-level Take Profit (TP1, TP2, TP3) with dynamic Stop-Loss (SL, SN, SF)
✅ Automated margin trading with borrowing & repayment logic
✅ Database synchronization for all open and closed trades
✅ Leverage management and precision handling for order sizes
✅ Real-time Telegram alerts for trade entries, updates, and closures
✅ Continuous monitoring and adaptive SL adjustment based on market conditions

📊 Trading Strategy – MACD Crossover

The bot implements a MACD crossover strategy to detect long/short opportunities:

BUY Signal 📈

MACD line crosses above the Signal line

MACD histogram turns positive

SELL Signal 📉

MACD line crosses below the Signal line

MACD histogram turns negative

Once a trade is opened, the bot automatically places Take Profit and Stop-Loss orders at calculated levels.

🏛 Bot Architecture

Market Data Collection (via KuCoin REST & WebSocket APIs)

Signal Detection (based on technical indicators)

Trade Execution (with leverage & margin management)

Dynamic Order Handling (multi-level TP & adaptive SL)

Database Synchronization (PostgreSQL)

Automated Trade Monitoring & Closure

Notifications via Telegram

🎯 Order Management (TP / SL)

TP1 (Take Profit 1): +3%

TP2 (Take Profit 2): +5%

TP3 (Take Profit 3): +7%

Initial SL: -3%

Dynamic SL (SN/SF): Moves progressively as TP levels are reached

Example Flow
1️⃣ BUY trade executed → Initial SL placed (-3%)
2️⃣ TP1 hit → SL moved to entry price (SN)
3️⃣ TP2 hit → SL moved to TP1 level (SF)
4️⃣ TP3 hit or SL triggered → Trade closed

🔒 Security & Reliability

API keys are securely stored in environment variables (.env)

Trade data and logs are stored in a private PostgreSQL database

Robust error handling and detailed logging implemented

Orders are validated before execution with safe defaults

💼 Project Goal

This project demonstrates my ability to design and implement production-ready algorithmic trading systems, highlighting skills in:

Advanced Python development

API integration (KuCoin, Telegram)

Automated trading strategy implementation

Database management & synchronization (PostgreSQL)

Real-time systems (WebSockets, asyncio)

Risk management & secure API handling

📢 Contact

Interested in discussing this project or potential collaborations?
Feel free to connect with me on LinkedIn:

🔗 Jérémy Rous – LinkedIn Profile