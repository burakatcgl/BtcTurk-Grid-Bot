# 📈 BtcTurk Auto Grid Trading Bot 

A robust, multi-threaded Grid Trading Bot designed specifically for the BtcTurk cryptocurrency exchange. Built with Python and Tkinter, it provides a seamless Graphical User Interface (GUI) to automate trades without needing to interact with the command line.

## ✨ Key Features

* **Algorithmic Grid Strategy:** Automatically places a grid of buy and sell limit orders around a central price.
* **Continuous Auto-Replenishment:** As soon as an order is executed, the bot dynamically replaces it with a counter-order to capture small price movements continuously.
* **📱 Telegram Integration:** Never miss a beat! The bot pushes real-time notifications for critical events directly to your Telegram app (Executed trades, Error logs, and Realized Profits).
* **Multi-threaded Architecture:** The trading engine runs on a separate thread from the GUI, ensuring the interface remains highly responsive.
* **Intuitive GUI (Tkinter):** Easily configure trading pairs, grid levels, percentage spacing, and investment amounts via the dashboard.

## 🚀 Getting Started

### Prerequisites
Make sure you have Python installed. Clone the repository and install the dependencies:
```bash
git clone [https://github.com/YOUR_USERNAME/BtcTurk-Grid-Bot.git](https://github.com/YOUR_USERNAME/BtcTurk-Grid-Bot.git)
cd BtcTurk-Grid-Bot
pip install -r requirements.txt