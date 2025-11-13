# TOKEN = "8432958693:AAEAFS0EeeVQYMNr7gCTwqaXbZzs4WlrQA8"  # توکن خود را اینجا بگذارید
# CHAT_ID = 1902352204  # آی‌دی عددی چت خود را اینجا بگذارید

import ccxt # <--- جایگزگزین requests
import pandas as pd
import pandas_ta as ta
from telegram import Update, Bot
from telegram.ext import Application, CommandHandler, ContextTypes
from datetime import datetime

# ------------------------------------------------------------------
# 1. CONFIGURATION
# ------------------------------------------------------------------
SPOT_MARKET = 'BTC/USDT'  # فرمت ccxt
FUTURES_MARKET = 'BTC/USDT:USDT' # فرمت ccxt برای فیوچرز
TOKEN = "8432958693:AAEAFS0EeeVQYMNr7gCTwqaXbZzs4WlrQA8"  # توکن خود را اینجا بگذارید
CHAT_ID = 1902352204  # آی‌دی عددی چت خود را اینجا بگذارید

# ------------------------------------------------------------------
# 2. THE MAIN DATA FUNCTION (CCXT VERSION)
# ------------------------------------------------------------------
def get_coinex_data(spot_market, futures_market):
    try:
        results = {}

        # --- راه‌اندازی CCXT ---
        exchange_spot = ccxt.coinex()
        exchange_futures = ccxt.coinex({
            'options': {
                'defaultType': 'swap', # برای دسترسی به فیوچرز
            }
        })

        # --- Part 1: K-line (Candles) ---
        # ccxt به طور خودکار پارامترهای صحیح را ارسال می‌کند
        ohlcv = exchange_spot.fetch_ohlcv(spot_market, '1h', limit=100)
        
        if not ohlcv or len(ohlcv) < 50:
            return {"error": "No K-line data returned from CCXT."}

        # ستون‌های ccxt: time, open, high, low, close, volume
        df = pd.DataFrame(ohlcv, columns=['time', 'open', 'high', 'low', 'close', 'volume'])
        
        # ccxt از قبل دیتای تمیز می‌دهد و نیازی به پاکسازی (ffill/dropna) ندارد
        
        # --- Indicator Calculation ---
        df.ta.ema(length=7, append=True)
        df.ta.ema(length=30, append=True)
        df.ta.rsi(length=14, append=True)
        macd_data = df.ta.macd(fast=12, slow=26, signal=9)
        
        df = pd.concat([df, macd_data], axis=1)

        # --- Read Data from the LAST COMPLETED candle (iloc[-2]) ---
        target_index = -2
        
        results['Close'] = df['close'].iloc[target_index]
        results['Volume'] = df['volume'].iloc[target_index]
        results['Time_ms'] = df['time'].iloc[target_index] # ccxt زمان را به ms می‌دهد
        results['EMA7'] = df['EMA_7'].iloc[target_index]
        results['EMA30'] = df['EMA_30'].iloc[target_index]
        results['RSI'] = df['RSI_14'].iloc[target_index]
        results['MACD_line'] = df['MACD_12_26_9'].iloc[target_index]
        results['MACD_signal'] = df['MACDs_12_26_9'].iloc[target_index]
        results['MACD_hist'] = df['MACDh_12_26_9'].iloc[target_index]
        
        if pd.isna(results['Time_ms']) or pd.isna(results['RSI']):
            return {"error": "Indicator calculation failed (NaN)."}

        # --- Part 2: Market Depth ---
        depth_data = exchange_spot.fetch_order_book(spot_market, limit=5)
        top_bids = depth_data['bids']
        top_asks = depth_data['asks']
        
        # [price, amount]
        results['Depth_Bids'] = sum([bid[1] for bid in top_bids])
        results['Depth_Asks'] = sum([ask[1] for ask in top_asks])

        # --- Part 3: Open Interest (OI) ---
        # ما از fetch_ticker در مارکت فیوچرز استفاده می‌کنیم
        ticker_data = exchange_futures.fetch_ticker(futures_market)
        
        # ccxt داده‌های OI را در فیلد 'info' (داده خام API) یا فیلدهای استاندارد قرار می‌دهد
        # ما دنبال 'value' (ارزش دلاری OI) می‌گردیم
        if 'info' in ticker_data and 'value' in ticker_data['info']:
            results['OI'] = float(ticker_data['info']['value'])
        elif 'openInterestValue' in ticker_data:
             results['OI'] = float(ticker_data['openInterestValue'])
        else:
            results['OI'] = "N/A" # اگر پیدا نشد
            
        return results

    except ccxt.NetworkError as e:
        return {"error": f"CCXT Network Error: {str(e)}"}
    except ccxt.ExchangeError as e:
        return {"error": f"CCXT Exchange Error: {str(e)}"}
    except Exception as e:
        return {"error": f"An unexpected error occurred in get_data: {str(e)}"}


# ------------------------------------------------------------------
# 3. TELEGRAM HANDLERS (این بخش دقیقاً مثل قبل است)
# ------------------------------------------------------------------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        f"Hello! I am the CoinEx analysis bot (CCXT Version).\n"
        f"Send /data to get 1-hour data for {SPOT_MARKET}."
    )

async def get_data_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Fetching all data from CoinEx (via CCXT)... Please wait.")
    
    data = get_coinex_data(SPOT_MARKET, FUTURES_MARKET)

    if "error" in data:
        await update.message.reply_text(f"❌ An error occurred: {data['error']}")
        return

    # --- Time Conversion (FIXED) ---
    # استفاده از utcfromtimestamp برای نمایش صحیح UTC
    dt_object = datetime.utcfromtimestamp(data['Time_ms'] / 1000) 
    candle_date = dt_object.strftime("%Y-%m-%d")
    candle_time = dt_object.strftime("%H:%M:%S")

    # شما در کد خودتان این را به -1 تغییر داده بودید. من هم همان را نگه می‌دارم.
    # اگر کندل "بسته شده" را می‌خواهید، این را به "Last Completed 1H Candle"
    # و target_index را در تابع بالا به -2 تغییر دهید.
    message = f"📊 **{SPOT_MARKET} Analysis (Current 1H Candle)**\n\n" 
    
    message += f"**Candle Info:**\n"
    message += f"    *Date (UTC):* `{candle_date}`\n"
    message += f"    *Time (Start):* `{candle_time}`\n"
    message += f"    *Price (Close):* `${data['Close']:,.2f}`\n"
    message += f"    *Volume:* `{data['Volume']:,.2f}`\n\n"

    message += f"**Indicators:**\n"
    message += f"    *EMA 7:* `{data['EMA7']:,.2f}`\n"
    message += f"    *EMA 30:* `{data['EMA30']:,.2f}`\n"
    message += f"    *RSI 14:* `{data['RSI']:.2f}`\n\n"
    
    message += f"**MACD (12, 26, 9):**\n"
    message += f"    *MACD Line:* `{data['MACD_line']:.2f}`\n"
    message += f"    *Signal Line:* `{data['MACD_signal']:.2f}`\n"
    message += f"    *Histogram:* `{data['MACD_hist']:.2f}`\n\n"

    message += f"**Market Depth (Top 5):**\n"
    if isinstance(data.get('Depth_Bids'), (int, float)):
        message += f"    *Bids:* `{data['Depth_Bids']:,.2f}`\n"
    else:
        message += f"    *Bids:* `{data.get('Depth_Bids', 'N/A')}`\n"
        
    if isinstance(data.get('Depth_Asks'), (int, float)):
        message += f"    *Asks:* `{data['Depth_Asks']:,.2f}`\n\n"
    else:
        message += f"    *Asks:* `{data.get('Depth_Asks', 'N/A')}`\n\n"

    message += f"**Futures Market ({FUTURES_MARKET.split(':')[0]}):**\n"
    if isinstance(data.get('OI'), (int, float)):
        message += f"    *Open Interest (OI):* `${data['OI']:,.0f}`\n"
    else:
        message += f"    *Open Interest (OI):* `{data.get('OI', 'N/A')}`\n"

    await update.message.reply_text(message, parse_mode='Markdown')

async def send_hourly_update(context: ContextTypes.DEFAULT_TYPE):
    print(f"Running hourly update at {datetime.now()}...")
    data = get_coinex_data(SPOT_MARKET, FUTURES_MARKET)
    
    if "error" in data:
        message = f"❌ Error in hourly update: {data['error']}"
    else:
        # --- Time Conversion (FIXED) ---
        # استفاده از utcfromtimestamp برای نمایش صحیح UTC
        dt_object = datetime.utcfromtimestamp(data['Time_ms'] / 1000)
        candle_time = dt_object.strftime("%H:%M") 
        
        message = f"📊 **Hourly Update {SPOT_MARKET} ({candle_time} UTC)**\n\n"
        message += f"**Price:** `${data['Close']:,.2f}`\n"
        message += f"**Volume:** `{data['Volume']:,.2f}`\n"
        message += f"*EMA 7:* `{data['EMA7']:,.2f}` | *EMA 30:* `{data['EMA30']:,.2f}`\n"
        message += f"**RSI 14:** `{data['RSI']:.2f}`\n"
        
        if isinstance(data.get('OI'), (int, float)):
            message += f"**OI:** `${data['OI']:,.0f}`\n"
        else:
            message += f"**OI:** `{data.get('OI', 'N/A')}`\n"
            
    await context.bot.send_message(chat_id=CHAT_ID, text=message, parse_mode='Markdown')
async def send_hourly_update(context: ContextTypes.DEFAULT_TYPE):
    print(f"Running hourly update at {datetime.now()}...")
    data = get_coinex_data(SPOT_MARKET, FUTURES_MARKET)
    
    if "error" in data:
        message = f"❌ Error in hourly update: {data['error']}"
    else:
        dt_object = datetime.fromtimestamp(data['Time_ms'] / 1000)
        candle_time = dt_object.strftime("%H:%M") 
        
        message = f"📊 **Hourly Update {SPOT_MARKET} ({candle_time} UTC)**\n\n"
        message += f"**Price:** `${data['Close']:,.2f}`\n"
        message += f"**Volume:** `{data['Volume']:,.2f}`\n"
        message += f"*EMA 7:* `{data['EMA7']:,.2f}` | *EMA 30:* `{data['EMA30']:,.2f}`\n"
        message += f"**RSI 14:** `{data['RSI']:.2f}`\n"
        
        if isinstance(data.get('OI'), (int, float)):
            message += f"**OI:** `${data['OI']:,.0f}`\n"
        else:
            message += f"**OI:** `{data.get('OI', 'N/A')}`\n"
            
    await context.bot.send_message(chat_id=CHAT_ID, text=message, parse_mode='Markdown')

# ------------------------------------------------------------------
# 4. MAIN FUNCTION (این بخش دقیقاً مثل قبل است)
# ------------------------------------------------------------------

def main():
    if TOKEN == "YOUR_TELEGRAM_BOT_TOKEN_HERE" or CHAT_ID == 123456789:
        print("!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!")
        print("Error: Please set your TOKEN and CHAT_ID at the top of the file.")
        print("!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!")
        return

    application = Application.builder().token(TOKEN).build()

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("data", get_data_command))

    job_queue = application.job_queue
    job_queue.run_repeating(send_hourly_update, interval=3600, first=10) 

    print("Bot is running (CCXT Stable Version)...")
    application.run_polling()

if __name__ == "__main__":
    main()