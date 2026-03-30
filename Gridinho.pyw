import tkinter as tk
from tkinter import scrolledtext, messagebox, ttk
import threading
import time
import requests
import hmac
import hashlib
import base64
import queue
from datetime import datetime
import os
from dotenv import load_dotenv

# Load environment variables for local security
load_dotenv()

MY_BTC_PUB = os.getenv("BTC_PUB_KEY")
MY_BTC_PRIV = os.getenv("BTC_PRIV_KEY")

# =============================================================================
# CONFIGURATION
# =============================================================================

API_BASE_URL = "https://api.btcturk.com"
USER_AGENT = "BtcTurkBot (Grid Trading Edition)"

# Suitable coins for Grid Trading (liquidity and stability are key)
GRID_COINS = ["BTC", "ETH", "BNB", "SOL", "XRP", "ADA", "AVAX", "DOT"]

ENDPOINTS = {
    "ticker": "/api/v2/ticker",
    "balance": "/api/v1/users/balances",
    "order": "/api/v1/order",
    "exchange_info": "/api/v2/server/exchangeinfo",
    "open_orders": "/api/v1/openOrders"
}

# Telegram Settings
TG_CHAT_ID = os.getenv("TG_ID")
TG_BOT_TOKEN = os.getenv("TG_TOKEN")

# =============================================================================
# LOGGING & NOTIFICATION SYSTEM
# =============================================================================

class ThreadSafeLogger:
    def __init__(self, log_queue):
        self.log_queue = log_queue

    def _send_telegram(self, message):
        try:
            if not TG_BOT_TOKEN or not TG_CHAT_ID:
                return
            url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage"
            payload = {"chat_id": TG_CHAT_ID, "text": message}
            requests.post(url, json=payload, timeout=5)
        except Exception as e:
            print(f"Telegram Error: {e}")

    def log(self, level, message):
        timestamp = datetime.now().strftime("%H:%M:%S")
        formatted = f"[{timestamp}][{level}] {message}"
        self.log_queue.put(formatted)
        print(formatted)

        # Push critical alerts to Telegram
        if level in ["TRADE", "ERROR", "GRID", "PROFIT"]:
            threading.Thread(target=self._send_telegram, args=(formatted,), daemon=True).start()

    def info(self, msg): self.log("INFO", msg)
    def error(self, msg): self.log("ERROR", msg)
    def warning(self, msg): self.log("WARNING", msg)
    def trade(self, msg): self.log("TRADE", msg)
    def grid(self, msg): self.log("GRID", msg)
    def profit(self, msg): self.log("PROFIT", msg)

# =============================================================================
# BTCTURK API CLIENT
# =============================================================================

class BtcTurkClient:
    def __init__(self, public_key, private_key, logger):
        self.public_key = public_key
        self.private_key = private_key
        self.logger = logger
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT})
        self.precisions = {} 

    def _generate_headers(self):
        try:
            nonce = str(int(time.time() * 1000))
            message = f"{self.public_key}{nonce}"
            secret_bytes = base64.b64decode(self.private_key)
            signature = hmac.new(secret_bytes, message.encode('utf-8'), hashlib.sha256).digest()
            sign_b64 = base64.b64encode(signature).decode('utf-8')
            return {
                "X-PCK": self.public_key,
                "X-Stamp": nonce,
                "X-Signature": sign_b64,
                "Content-Type": "application/json"
            }
        except Exception as e:
            self.logger.error(f"Authentication Key Error: {e}")
            return {}

    def sync_exchange_info(self):
        try:
            url = f"{API_BASE_URL}{ENDPOINTS['exchange_info']}"
            resp = self.session.get(url, timeout=10)
            data = resp.json()
            if data.get("success"):
                for s in data["data"]["symbols"]:
                    pair = s["nameNormalized"]
                    self.precisions[pair] = {
                        "price_scale": s["numeratorScale"],
                        "amount_scale": s["denominatorScale"],
                        "min_total": float(s["filters"][0]["minExchangeValue"])
                    }
                return True
            return False
        except Exception:
            return False

    def get_ticker(self, pair):
        try:
            url = f"{API_BASE_URL}{ENDPOINTS['ticker']}"
            resp = self.session.get(url, params={"pairSymbol": pair}, timeout=5)
            data = resp.json()
            if data.get("success"):
                return data["data"][0]
            return None
        except Exception:
            return None

    def get_balance(self, asset):
        try:
            url = f"{API_BASE_URL}{ENDPOINTS['balance']}"
            headers = self._generate_headers()
            resp = self.session.get(url, headers=headers, timeout=5)
            if resp.status_code == 401: return 0.0
            data = resp.json()
            if data.get("success"):
                for bal in data["data"]:
                    if bal["asset"] == asset:
                        return float(bal["free"])
            return 0.0
        except Exception:
            return 0.0

    def place_order(self, pair, quantity, price, order_type, method="limit"):
        try:
            url = f"{API_BASE_URL}{ENDPOINTS['order']}"
            headers = self._generate_headers()
            
            # Format numbers to avoid API rejection (e.g., 385.249999)
            if pair in self.precisions:
                prec = self.precisions[pair]
                p_scale = prec['price_scale']
                q_scale = prec['amount_scale']
            else:
                p_scale, q_scale = 2, 2

            price = float(format(price, f".{p_scale}f"))
            quantity = float(format(quantity, f".{q_scale}f"))

            payload = {
                "quantity": quantity,
                "price": price,
                "orderMethod": method,
                "orderType": order_type,
                "pairSymbol": pair
            }
            
            self.logger.trade(f"Order: {order_type.upper()} {quantity} {pair} @ {price}")
            resp = self.session.post(url, headers=headers, json=payload, timeout=5)
            result = resp.json()
            
            if result.get("success"):
                order_id = result['data']['id']
                self.logger.trade(f"✅ Order Successful! ID: {order_id}")
                return order_id
            else:
                self.logger.error(f"❌ Order Rejected (Price: {price}): {result.get('message')}")
                return None
        except Exception as e:
            self.logger.error(f"Order Error: {e}")
            return None

    def get_open_orders(self, pair):
        try:
            url = f"{API_BASE_URL}{ENDPOINTS['open_orders']}"
            headers = self._generate_headers()
            resp = self.session.get(url, headers=headers, params={"pairSymbol": pair}, timeout=5)
            data = resp.json()
            if data.get("success"):
                return data.get("data", {}).get("bids", []), data.get("data", {}).get("asks", [])
            return [], []
        except Exception:
            return [], []

# =============================================================================
# GRID TRADING ENGINE
# =============================================================================

class GridTradingEngine(threading.Thread):
    def __init__(self, client, logger, update_gui_cb):
        super().__init__()
        self.client = client
        self.logger = logger
        self.update_gui_cb = update_gui_cb
        self.running = False
        self.daemon = True
        
        # Strategy Parameters
        self.pair = None
        self.grid_levels = 10 
        self.grid_spacing = 0.01  # 1% spacing
        self.amount_per_grid = 50 
        self.center_price = 0
        self.total_profit = 0
        
        # Order Tracking
        self.buy_orders = {}  # {price: order_id}
        self.sell_orders = {}  # {price: order_id}

    def start_strategy(self, pair, levels, spacing, amount):
        self.pair = f"{pair}_TRY"
        self.grid_levels = int(levels)
        self.grid_spacing = float(spacing) / 100 
        self.amount_per_grid = float(amount)
        self.running = True
        self.start()

    def stop_strategy(self):
        self.running = False

    def run(self):
        self.logger.info(f"🔷 Grid Trading Initialized: {self.pair}")
        
        if not self.client.sync_exchange_info():
            self.logger.error("Failed to fetch exchange data!")
            self.running = False
            return

        # Determine center price
        ticker = self.client.get_ticker(self.pair)
        if not ticker:
            self.logger.error("Failed to fetch current ticker price!")
            self.running = False
            return
            
        self.center_price = float(ticker["last"])
        self.logger.grid(f"📍 Center Price: {self.center_price}")
        
        # Setup initial grid
        self._create_grid()
        
        # Main monitoring loop
        while self.running:
            try:
                self._check_and_replace_orders()
                time.sleep(5)  # Check every 5 seconds
            except Exception as e:
                self.logger.error(f"Grid Engine Exception: {e}")
                time.sleep(10)

    def _create_grid(self):
        """Generates grid levels and places initial limit orders"""
        self.logger.grid("🔧 Constructing grid levels...")
        coin = self.pair.split("_")[0]
        
        # BUY LEVELS (Below center price)
        for i in range(1, self.grid_levels + 1):
            price = self.center_price * (1 - self.grid_spacing * i)
            quantity = self.amount_per_grid / price
            
            order_id = self.client.place_order(self.pair, quantity, price, "buy", "limit")
            
            if order_id:
                self.buy_orders[price] = order_id
                self.logger.grid(f"🟢 BUY #{i}: {price:.2f} TRY")
            time.sleep(0.5)  # Respect rate limits
        
        # SELL LEVELS (Above center price)
        current_balance = self.client.get_balance(coin)
        
        if current_balance > 0:
            quantity_per_level = current_balance / self.grid_levels
            for i in range(1, self.grid_levels + 1):
                price = self.center_price * (1 + self.grid_spacing * i)
                order_id = self.client.place_order(self.pair, quantity_per_level, price, "sell", "limit")
                
                if order_id:
                    self.sell_orders[price] = order_id
                    self.logger.grid(f"🔴 SELL #{i}: {price:.2f} TRY")
                time.sleep(0.5)
        else:
            self.logger.warning("⚠️ Insufficient coin balance. Only buy orders placed.")
        
        self.logger.grid(f"✅ Grid Setup Complete: {len(self.buy_orders)} Buys, {len(self.sell_orders)} Sells")

    def _check_and_replace_orders(self):
        """Monitors executed orders and replaces them to maintain the grid"""
        bids, asks = self.client.get_open_orders(self.pair)
        active_order_ids = [o["id"] for o in bids + asks]
        
        # VERIFY BUY ORDERS
        for price, order_id in list(self.buy_orders.items()):
            if order_id not in active_order_ids:
                self.logger.profit(f"💰 BUY EXECUTED: {price:.2f} TRY")
                
                # Place matching sell order one tier up
                sell_price = price * (1 + self.grid_spacing)
                quantity = self.amount_per_grid / price
                
                new_order_id = self.client.place_order(self.pair, quantity, sell_price, "sell", "limit")
                if new_order_id:
                    self.sell_orders[sell_price] = new_order_id
                    profit = (sell_price - price) * quantity
                    self.total_profit += profit
                    self.logger.profit(f"📈 Profit Target Set: {sell_price:.2f} TRY | Potential: {profit:.2f} TRY")
                    self.logger.profit(f"💎 Total Profit: {self.total_profit:.2f} TRY")
                
                # Replace the executed buy order
                new_buy_id = self.client.place_order(self.pair, quantity, price, "buy", "limit")
                if new_buy_id:
                    self.buy_orders[price] = new_buy_id
                else:
                    del self.buy_orders[price]
        
        # VERIFY SELL ORDERS
        for price, order_id in list(self.sell_orders.items()):
            if order_id not in active_order_ids:
                self.logger.profit(f"💵 SELL EXECUTED: {price:.2f} TRY")
                
                # Place matching buy order one tier down
                buy_price = price * (1 - self.grid_spacing)
                quantity = self.amount_per_grid / buy_price
                
                new_order_id = self.client.place_order(self.pair, quantity, buy_price, "buy", "limit")
                if new_order_id:
                    self.buy_orders[buy_price] = new_order_id
                
                profit = (price - buy_price) * quantity
                self.total_profit += profit
                self.logger.profit(f"✅ PROFIT REALIZED: {profit:.2f} TRY")
                self.logger.profit(f"💎 Total Profit: {self.total_profit:.2f} TRY")
                
                del self.sell_orders[price]
        
        # Update GUI Callback
        ticker = self.client.get_ticker(self.pair)
        if ticker:
            current_price = float(ticker["last"])
            self.update_gui_cb(
                f"{self.pair} | Active: {len(self.buy_orders)}B/{len(self.sell_orders)}S",
                current_price,
                self.total_profit
            )

# =============================================================================
# GRAPHICAL USER INTERFACE (GUI)
# =============================================================================

class GridBotApp:
    def __init__(self, root):
        self.root = root
        self.root.title("🔷 BtcTurk Grid Trading Bot")
        self.root.geometry("1000x750")
        
        self.log_queue = queue.Queue()
        self.logger = ThreadSafeLogger(self.log_queue)
        self.client = None
        self.engine = None
        
        self._init_ui()
        self._monitor_queue()

    def _init_ui(self):
        style = ttk.Style()
        style.configure("Price.TLabel", font=("Consolas", 14, "bold"), foreground="#2E86DE")
        style.configure("Profit.TLabel", font=("Consolas", 14, "bold"), foreground="#27AE60")

        # Authentication Panel
        frame_auth = ttk.LabelFrame(self.root, text="🔐 Authentication")
        frame_auth.pack(fill="x", padx=10, pady=5)
        
        ttk.Label(frame_auth, text="Public Key:").grid(row=0, column=0, padx=5, pady=5)
        self.ent_pub = ttk.Entry(frame_auth, width=35)
        self.ent_pub.insert(0, str(MY_BTC_PUB) if MY_BTC_PUB else "")
        self.ent_pub.config(state='readonly')
        self.ent_pub.grid(row=0, column=1, padx=5, pady=5)
        
        ttk.Label(frame_auth, text="Private Key:").grid(row=0, column=2, padx=5, pady=5)
        self.ent_priv = ttk.Entry(frame_auth, width=35, show="*")
        self.ent_priv.insert(0, str(MY_BTC_PRIV) if MY_BTC_PRIV else "")
        self.ent_priv.config(state='readonly')
        self.ent_priv.grid(row=0, column=3, padx=5, pady=5)
        
        ttk.Button(frame_auth, text="CONNECT", command=self.do_auth).grid(row=0, column=4, padx=10, pady=5)

        # Strategy Panel
        frame_grid = ttk.LabelFrame(self.root, text="⚙️ Grid Strategy Settings")
        frame_grid.pack(fill="x", padx=10, pady=5)
        
        ttk.Label(frame_grid, text="Asset:").grid(row=0, column=0, padx=5, pady=5)
        self.cmb_coin = ttk.Combobox(frame_grid, values=GRID_COINS, width=10, state="readonly")
        self.cmb_coin.set("BTC")
        self.cmb_coin.grid(row=0, column=1, padx=5, pady=5)
        
        ttk.Label(frame_grid, text="Grid Levels:").grid(row=0, column=2, padx=5, pady=5)
        self.spn_levels = tk.Spinbox(frame_grid, from_=5, to=20, width=8)
        self.spn_levels.delete(0, tk.END)
        self.spn_levels.insert(0, "10")
        self.spn_levels.grid(row=0, column=3, padx=5, pady=5)
        
        ttk.Label(frame_grid, text="Spacing (%):").grid(row=0, column=4, padx=5, pady=5)
        self.spn_spacing = tk.Spinbox(frame_grid, from_=0.5, to=5, increment=0.5, width=8)
        self.spn_spacing.delete(0, tk.END)
        self.spn_spacing.insert(0, "1")
        self.spn_spacing.grid(row=0, column=5, padx=5, pady=5)
        
        ttk.Label(frame_grid, text="Amount/Level (TRY):").grid(row=1, column=0, padx=5, pady=5)
        self.ent_amount = ttk.Entry(frame_grid, width=10)
        self.ent_amount.insert(0, "50")
        self.ent_amount.grid(row=1, column=1, padx=5, pady=5)
        
        self.btn_start = ttk.Button(frame_grid, text="🚀 START", command=self.start_bot, state="disabled")
        self.btn_start.grid(row=1, column=3, padx=20, pady=5)
        
        self.btn_stop = ttk.Button(frame_grid, text="⏹ STOP", command=self.stop_bot, state="disabled")
        self.btn_stop.grid(row=1, column=4, padx=5, pady=5)

        # Dashboard
        self.lbl_status = ttk.Label(self.root, text="⏸ Status: Idle", style="Price.TLabel")
        self.lbl_status.pack(pady=10)
        
        self.lbl_profit = ttk.Label(self.root, text="💰 Total Profit: 0.00 TRY", style="Profit.TLabel")
        self.lbl_profit.pack(pady=5)

        # Terminal / Log Output
        self.txt_log = scrolledtext.ScrolledText(self.root, height=22, font=("Consolas", 9), state='disabled', bg="#1E1E1E", fg="#00FF00")
        self.txt_log.pack(fill="both", expand=True, padx=10, pady=5)

    def do_auth(self):
        pub = str(MY_BTC_PUB).strip() if MY_BTC_PUB else ""
        priv = str(MY_BTC_PRIV).strip() if MY_BTC_PRIV else ""
        
        if not pub or not priv:
            messagebox.showerror("Error", "API keys not found in .env file!")
            return

        try:
            self.client = BtcTurkClient(pub, priv, self.logger)
            self.logger.info("Testing connection...")
            
            if self.client.sync_exchange_info():
                bal = self.client.get_balance("TRY")
                self.logger.info(f"✅ Connection Successful! Balance: {bal:.2f} TRY")
                messagebox.showinfo("Success", f"Connected to BtcTurk!\n💰 Balance: {bal:.2f} TRY")
                self.btn_start.config(state="normal")
            else:
                self.logger.error("❌ Connection failed! Check your API keys.")
                messagebox.showerror("Error", "Could not connect to the exchange!")
        except Exception as e:
            self.logger.error(f"System Error: {e}")

    def start_bot(self):
        try:
            coin = self.cmb_coin.get()
            levels = self.spn_levels.get()
            spacing = self.spn_spacing.get()
            amount = self.ent_amount.get()
            
            self.engine = GridTradingEngine(self.client, self.logger, self.update_status)
            self.engine.start_strategy(coin, levels, spacing, amount)
            
            self.btn_start.config(state="disabled")
            self.btn_stop.config(state="normal")
            self.logger.info(f"🚀 Bot Started: {coin} | {levels} levels | {spacing}% spacing")
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to start: {e}")

    def stop_bot(self):
        if self.engine:
            self.engine.stop_strategy()
        self.btn_start.config(state="normal")
        self.btn_stop.config(state="disabled")
        self.logger.info("⏹ Bot Stopped")

    def _monitor_queue(self):
        """Continuously checks the queue for new log messages to print to the GUI"""
        try:
            while True:
                msg = self.log_queue.get_nowait()
                self.txt_log.config(state='normal')
                self.txt_log.insert(tk.END, msg + "\n")
                self.txt_log.see(tk.END)
                self.txt_log.config(state='disabled')
        except queue.Empty:
            pass
        finally:
            self.root.after(100, self._monitor_queue)

    def update_status(self, text, price, profit):
        self.root.after(0, lambda: self.lbl_status.config(text=f"📊 {text} | Price: {price:.2f} TRY"))
        self.root.after(0, lambda: self.lbl_profit.config(text=f"💰 Total Profit: {profit:.2f} TRY"))

if __name__ == "__main__":
    root = tk.Tk()
    app = GridBotApp(root)
    root.mainloop()