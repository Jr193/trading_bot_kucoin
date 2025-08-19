import time
from numpy import nan as npNaN
import pandas as pd
from kucoin.base_request.base_request import KucoinBaseRestApi
from kucoin.client import Market, Trade, User, Margin, MarginData
from ta.volatility import BollingerBands
from ta.trend import EMAIndicator, MACD, IchimokuIndicator
from ta.momentum import RSIIndicator
import math
import pandas_ta as ta
import random
import os
import psycopg2
from dotenv import load_dotenv
import requests
from threading import Thread
import uuid
import base64
import hashlib
import hmac
import json

# Chargement des API Keys depuis le fichier .env
load_dotenv()

KUCOIN_API_KEY = os.getenv('KUCOIN_API_KEY')
KUCOIN_API_SECRET = os.getenv('KUCOIN_API_SECRET')
KUCOIN_API_PASSPHRASE = os.getenv('KUCOIN_API_PASSPHRASE')

# Ajout de logs pour voir si les clés sont chargées
print(f"KUCOIN_API_KEY loaded: {KUCOIN_API_KEY is not None}")
print(f"KUCOIN_API_SECRET loaded: {KUCOIN_API_SECRET is not None}")
print(f"KUCOIN_API_PASSPHRASE loaded: {KUCOIN_API_PASSPHRASE is not None}")

# Utilisation des noms de variables du fichier .env
TELEGRAM_BOT_TOKEN = os.getenv('TELEGRAM_TOKEN')
TELEGRAM_CHAT_ID = os.getenv('CHAT_ID')
print(f"Telegram bot token loaded: {TELEGRAM_BOT_TOKEN is not None}")
print(f"Telegram chat ID loaded: {TELEGRAM_CHAT_ID is not None}")

def get_server_timestamp(retries=3, delay=5):
    url = 'https://api.kucoin.com/api/v1/timestamp'
    print(f"[LOG] Tentative de synchronisation du timestamp avec l'URL: {url}")

    for attempt in range(retries):
        try:
            response = requests.get(url, timeout=10)
            print(f"[LOG] Statut de la réponse : {response.status_code}")
            print(f"[LOG] Contenu de la réponse : {response.text}")

            if response.status_code == 200:
                response_json = response.json()
                # Vérifiez que le code est correct et que le champ 'data' est présent
                if response_json.get('code') == "200000" and 'data' in response_json:
                    return response_json['data']
                else:
                    print(f"[ERROR] Réponse inattendue de KuCoin: code={response_json.get('code')}, data={response_json.get('data')}")
            else:
                print(f"[ERROR] Erreur de synchronisation de timestamp: {response.status_code} - {response.text}")

        except requests.exceptions.RequestException as e:
            print(f"[ERROR] Erreur lors de la requête de synchronisation de timestamp (tentative {attempt + 1}/{retries}) : {e}")

        # Attente avant de réessayer
        if attempt < retries - 1:
            time.sleep(delay)

    # Si nous échouons après les tentatives
    raise Exception(f"Erreur de synchronisation de timestamp après {retries} tentatives")

def generate_signature(timestamp, method, endpoint, secret, passphrase, body=None):
    str_to_sign = f"{timestamp}{method}{endpoint}"
    if body:
        str_to_sign += body
    signature = base64.b64encode(
        hmac.new(secret.encode('utf-8'), str_to_sign.encode('utf-8'), hashlib.sha256).digest()
    ).decode()
    return signature

# Connexion à KuCoin pour récupérer les données de marché
try:
    print("Tentative de connexion à KuCoin pour récupérer les données de marché...")
    market_client = Market()
    print("Connexion à KuCoin réussie pour récupérer les données de marché.")
except Exception as e:
    print(f"Erreur lors de la connexion au marché KuCoin: {e}")

# Connexion pour effectuer des transactions (Cross margin trading)
try:
    print("Tentative de connexion pour les transactions KuCoin...")
    trade_client = Trade(KUCOIN_API_KEY, KUCOIN_API_SECRET, KUCOIN_API_PASSPHRASE)
    print("Connexion à KuCoin réussie pour les transactions.")
except Exception as e:
    print(f"Erreur lors de la connexion pour les transactions KuCoin: {e}")

# Connexion pour les informations utilisateur (y compris margin account)
try:
    print("Tentative de connexion pour les informations sur le compte de marge KuCoin...")
    margin_client = Margin(KUCOIN_API_KEY, KUCOIN_API_SECRET, KUCOIN_API_PASSPHRASE)
    print("Connexion à KuCoin réussie pour les informations sur le compte de marge.")
except Exception as e:
    print(f"Erreur lors de la connexion pour les informations utilisateur KuCoin: {e}")

# Fonction pour obtenir les soldes sur le compte cross margin (v3)
def get_margin_balances_v3(is_isolated=False):
    try:
        # Paramètres pour le type de compte (cross ou isolé)
        params = {
            'isIsolated': str(is_isolated).lower()
        }

        # Appel API pour obtenir les informations sur le compte de marge via l'API v1 appropriée
        response = trade_client._request('GET', '/api/v1/margin/account', params=params)

        # Impression de la réponse brute pour comprendre la structure
        #print("[DEBUG] Réponse brute du compte de marge:", json.dumps(response, indent=4))

        # Vérification si la réponse contient les informations sur les soldes
        if 'accounts' in response and isinstance(response['accounts'], list):
            total_balance = 0.0
            # Boucle sur chaque élément du compte de marge
            for asset in response['accounts']:
                if isinstance(asset, dict):
                    # Vérifier si la devise est dans la liste des devises recherchées
                    if asset['currency'] in ['USDT', 'ETH', 'BNB', 'SOL']:
                        try:
                            # Convertir le solde disponible en float s'il est présent
                            available_balance = float(asset.get('availableBalance', 0.0))
                            print(f"[DEBUG] Solde trouvé pour {asset['currency']}: {available_balance}")
                            total_balance += available_balance
                        except ValueError:
                            print(f"[ERROR] Erreur de conversion du solde pour la devise {asset['currency']}")
                    #else:
                        #print(f"[DEBUG] Devise ignorée : {asset['currency']}")
                else:
                    print("[ERROR] Un des éléments de la réponse n'est pas un dictionnaire.")
        else:
            print("[ERROR] La réponse n'est pas du type attendu ou 'accounts' est manquant.")
            return 0.0

        return total_balance

    except Exception as e:
        print(f"[ERROR] Erreur lors de la récupération des soldes du compte de marge : {e}")
        return 0.0

# Appel de la fonction pour tester le solde sur marge cross
solde_marge = get_margin_balances_v3()
print(f"Solde total de marge en USDT, ETH, BNB, SOL: {solde_marge}")

# Fonction pour récupérer le prix actuel
def get_current_price(symbol):
    """Récupère le prix actuel d'un symbole depuis KuCoin."""
    print(f"Récupération du prix pour {symbol}...")
    try:
        ticker = market_client.get_ticker(symbol)
        print(f"Prix actuel pour {symbol} récupéré avec succès: {ticker['price']}")
        return float(ticker['price'])
    except Exception as e:
        print(f"Erreur lors de la récupération du prix pour {symbol}: {e}")
        return None

def send_telegram_message(message):
    print("Envoi du message à Telegram...")
    telegram_api_url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        'chat_id': TELEGRAM_CHAT_ID,
        'text': message
    }

    try:
        response = requests.post(telegram_api_url, data=payload)
        response.raise_for_status()  # Lève une erreur si le statut n'est pas 200

        if response.status_code == 200:
            print("Message envoyé avec succès à Telegram.")
        else:
            print(f"Erreur lors de l'envoi du message: {response.status_code}, {response.text}")
    except requests.exceptions.RequestException as e:
        print(f"Erreur lors de l'envoi du message : {e}")

def initialize_database():
    global db_connection  # Déclarez cette variable comme globale
    try:
        # Vérifier si DATABASE_URL est configurée
        DATABASE_URL = os.getenv('DATABASE_URL')
        if not DATABASE_URL:
            print("[ERROR] La variable d'environnement 'DATABASE_URL' n'est pas définie. Impossible d'initialiser la base de données.")
            return False  # Indiquer l'échec de l'initialisation

        # Connexion à la base de données PostgreSQL
        print("Connexion à la base de données PostgreSQL...")
        db_connection = psycopg2.connect(DATABASE_URL)
        cursor = db_connection.cursor()

        # Utiliser le schéma 'public'
        cursor.execute("SET search_path TO public;")

        # Vérification explicite si la table 'trades' existe
        cursor.execute("""
            SELECT EXISTS (
                SELECT FROM information_schema.tables 
                WHERE table_schema = 'public' AND table_name = 'trades'
            );
        """)
        table_exists = cursor.fetchone()[0]

        if not table_exists:
            # Si la table n'existe pas, la créer
            print("Création de la table 'trades'...")
            cursor.execute('''
                CREATE TABLE public.trades (
                    id SERIAL PRIMARY KEY,
                    symbol TEXT,
                    side TEXT,
                    entry_price REAL,
                    tp1 REAL,
                    tp2 REAL,
                    tp3 REAL,
                    sl TEXT,
                    status TEXT,
                    reset TEXT,
                    strategy_used TEXT,
                    strategy TEXT,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    tp1_hit BOOLEAN DEFAULT FALSE,
                    tp2_hit BOOLEAN DEFAULT FALSE,
                    tp3_hit BOOLEAN DEFAULT FALSE
                    close_time TIMESTAMP,
                    clientoid VARCHAR(255),
                    orderid VARCHAR(255),
                    size REAL,
                    price REAL,
                    leverage REAL,
                    type TEXT,
                    new_sl_placed BOOLEAN DEFAULT FALSE
                )
            ''')
            print("Table 'trades' créée.")
            db_connection.commit()
        
        else:
            print("Table 'trades' existe déjà.")

            # ✅ Ajout de la colonne 'new_sl_placed' si elle n'existe pas déjà
            cursor.execute("""
                DO $$ 
                BEGIN
                    IF NOT EXISTS (SELECT 1 FROM information_schema.columns 
                                   WHERE table_schema = 'public' 
                                   AND table_name = 'trades' 
                                   AND column_name = 'new_sl_placed') THEN
                        ALTER TABLE trades ADD COLUMN new_sl_placed BOOLEAN DEFAULT FALSE;
                    END IF;
                END $$;
            """)
            print("[INFO] Vérification et ajout de la colonne 'new_sl_placed' si nécessaire.")

        # ✅ Ajoute la contrainte UNIQUE sur 'orderid' (si elle n'existe pas déjà)
        cursor.execute("""
            DO $$ 
            BEGIN
                IF NOT EXISTS (SELECT 1 FROM information_schema.table_constraints 
                               WHERE table_schema = 'public' 
                               AND table_name = 'trades' 
                               AND constraint_name = 'unique_orderid') THEN
                    ALTER TABLE trades ADD CONSTRAINT unique_orderid UNIQUE (orderid);
                END IF;
            END $$;
        """)
        print("[INFO] Contrainte UNIQUE sur 'orderid' vérifiée et appliquée.")

        # Sauvegarde et fermeture du curseur
        db_connection.commit()
        cursor.close()
        print("[INFO] Base de données initialisée avec succès.")
        return True  # Indiquer que tout s'est bien passé

    except psycopg2.Error as e:
        print(f"[ERROR] Erreur lors de la connexion à PostgreSQL : {e}")
        return False  # Indiquer l'échec de l'initialisation

def log_database_trades():
    """
    Affiche les contenus actuels de la table `trades` pour vérification.
    """
    try:
        cursor = db_connection.cursor()
        cursor.execute("SELECT * FROM trades ORDER BY id DESC;")  # Récupère les derniers trades
        rows = cursor.fetchall()
        
        print("[DEBUG] Contenu actuel de la table `trades` :")
        for row in rows:
            print(row)  # Affiche chaque ligne de la table

        cursor.close()
    except Exception as e:
        print(f"[ERROR] Impossible de récupérer les trades depuis la base de données : {e}")

def fetch_active_trades_kucoin():
    """
    Récupère les ordres ouverts via l'API KuCoin et les synchronise avec TRADES_RUNNING
    ainsi qu'avec la base de données PostgreSQL. Supprime également les trades clôturés.
    """
    global TRADES_RUNNING

    try:
        print("🔄 [INFO] Tentative de récupération des ordres actifs sur KuCoin...")
        response = trade_client.get_order_list(status='active', tradeType='MARGIN_TRADE')
        print(f"[DEBUG] 📊 Données brutes des ordres actifs : {response['items']}")

        if not response or 'items' not in response or len(response['items']) == 0:
            print("🧹 [INFO] Aucun trade actif trouvé. Suppression des anciens trades...")

            cursor = db_connection.cursor()
            # Suppression des trades marqués comme 'closed' en plus des conditions existantes
            cursor.execute("""
                DELETE FROM trades 
                WHERE status = 'closed'
                OR status IS NULL 
                OR entry_price IS NULL
                OR (
                    status = 'open'
                    AND clientoid NOT IN (
                        SELECT DISTINCT clientoid FROM trades 
                        WHERE clientoid NOT LIKE '%-TP%' 
                        AND clientoid NOT LIKE '%-SL%'
                    )
                );
            """)

            deleted_count = cursor.rowcount  
            db_connection.commit()
            cursor.close()

            print(f"✅ [INFO] {deleted_count} trades supprimés de la base de données.")
            TRADES_RUNNING = {}
            return

        cursor = db_connection.cursor()
        active_trades = {}
        main_trades = set()

        for order in response['items']:
            print(f"[DEBUG] 🔍 Données brutes pour l'ordre : {order}")
            symbol = order['symbol']
            clientOid = order.get('clientOid', 'N/A')

            # Vérifie si c'est un ordre TP ou SL
            if "-TP" in clientOid or "-SL" in clientOid:
                print(f"🛑 [INFO] Ignoré (TP ou SL) : {clientOid}")
                main_oid = clientOid.split('-')[0]  # Récupérer l'OID du trade principal
                main_trades.add(main_oid)  # Sauvegarde pour vérification après
                continue

            status = "open" if order['isActive'] else "closed"

            try:
                cursor.execute("""
                    INSERT INTO trades (symbol, side, entry_price, orderid, clientoid, size, status, timestamp)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, NOW())
                    ON CONFLICT (orderid) DO UPDATE
                    SET status = EXCLUDED.status, entry_price = EXCLUDED.entry_price, size = EXCLUDED.size;
                """, (
                    symbol, order['side'], float(order['price']), order['id'], clientOid, float(order['size']), status
                ))
                db_connection.commit()
                print(f"✅ [INFO] Trade actif mis à jour : {clientOid} ({symbol})")
            except Exception as e:
                print(f"[ERROR] ❌ Erreur lors de l'insertion/mise à jour du trade {clientOid} : {e}")
                db_connection.rollback()

            trade_details = {
                'position': order['side'],
                'entry_price': float(order['price']),
                'order_id': order['id'],
                'size': float(order['size']),
                'status': status
            }

            active_trades[symbol] = trade_details

        TRADES_RUNNING = active_trades
        cursor.close()

    except Exception as e:
        print(f"[ERROR] ❌ Impossible de synchroniser les trades actifs avec KuCoin : {e}") 

def fetch_active_sl_orders_kucoin():
    """
    Récupère les ordres Stop-Loss actifs (SL et SN) depuis KuCoin via l'endpoint spécifique `/api/v1/stop-order`.
    """
    try:
        print("🔄 [INFO] Récupération des ordres Stop-Loss actifs via `/api/v1/stop-order`...")
        
        # Requête API pour récupérer les SL actifs
        response = margin_data.request('GET', '/api/v1/stop-order', params={'status': 'active', 'tradeType': 'MARGIN_TRADE'})

        if not response or 'items' not in response or len(response['items']) == 0:
            print("🛑 [INFO] Aucun Stop-Loss actif trouvé.")
            return []

        sl_orders = []
        for order in response['items']:
            clientOid = order.get('clientOid', '')

            # Vérifie si c'est un Stop-Loss initial (-SL) ou un Stop-Loss modifié (-SN)(-SF)
            if "-SL" in clientOid:
                sl_orders.append(order)
                print(f"✅ [INFO] SL trouvé : {clientOid} (Symbol: {order['symbol']}, Order ID: {order['id']})")
            elif "-SN" in clientOid:
                sl_orders.append(order)
                print(f"✅ [INFO] SN trouvé : {clientOid} (Symbol: {order['symbol']}, Order ID: {order['id']})")
            elif "-SF" in clientOid:
                sl_orders.append(order)
                print(f"✅ [INFO] SN trouvé : {clientOid} (Symbol: {order['symbol']}, Order ID: {order['id']})")

        print(f"📊 [INFO] Total SL/SN récupérés : {len(sl_orders)}")
        return sl_orders

    except Exception as e:
        print(f"[ERROR] ❌ Erreur lors de la récupération des SL actifs : {e}")
        return []

def get_trade_details_by_order_id(order_id):
    """
    Récupère les détails d'un trade spécifique en utilisant son order_id.
    :param order_id: Identifiant unique du trade sur KuCoin.
    :return: Dictionnaire contenant les détails du trade, ou None s'il n'est pas trouvé.
    """
    global db_connection
    try:
        cursor = db_connection.cursor()
        query = "SELECT * FROM trades WHERE orderid = %s"
        cursor.execute(query, (order_id,))
        trade = cursor.fetchone()
        cursor.close()
        if trade:
            return {
                'symbol': trade[1],
                'side': trade[2],
                'entry_price': trade[3],
                'tp1': trade[4],
                'tp2': trade[5],
                'tp3': trade[6],
                'current_sl': trade[7],
                'size': trade[16],
                'clientOid': trade[15]
            }
        else:
            print(f"[DEBUG] Aucun trade trouvé pour l'order_id: {order_id}")
            return None
    except Exception as e:
        print(f"[ERROR] Impossible de récupérer les détails du trade: {e}")
        return None

# Variables globales
CACHE = {}
CACHE_TIMEOUT = 300
TRADES_RUNNING = {}
NUM_TRADES_RUNNING = 0
MAX_TRADES = 3
ALLOCATION_PER_TRADE = 0.30

# Fonction pour obtenir les données de l'API KuCoin avec cache local
def get_kucoin_data(symbol, interval, limit=300):
    cache_key = f'{symbol}_{interval}'
    current_time = time.time()

    # Vérification si les données sont dans le cache
    if cache_key in CACHE and current_time - CACHE[cache_key]['timestamp'] < CACHE_TIMEOUT:
        print(f"[LOG] Fetching {symbol} data from cache")
        return CACHE[cache_key]['data']

    try:
        # Récupération des données de chandeliers depuis KuCoin
        klines = market_client.get_kline(symbol, interval, limit=limit)
        if not klines or len(klines) == 0:
            print(f"[ERROR] No data received from KuCoin for {symbol}.")
            return None

        # Log des 5 premières lignes reçues
        #print(f"[LOG] Data received from KuCoin for {symbol}: {klines[:5]}...")  # Affichage des 5 premières lignes

        # Conversion des données reçues en DataFrame
        try:
            df = pd.DataFrame(klines, columns=['timestamp', 'open', 'close', 'high', 'low', 'volume', 'turnover'])
            #print(f"[LOG] DataFrame created for {symbol} with columns: {df.columns.tolist()}")
            #print(f"[DEBUG] First 5 rows of DataFrame for {symbol}:\n{df.head()}")
        except Exception as e:
            print(f"[ERROR] Error during DataFrame creation for {symbol}: {e}")
            return None

        # Conversion de la colonne 'timestamp' en format datetime
        try:
            df['timestamp'] = pd.to_datetime(df['timestamp'].astype(int), unit='s')
            #print(f"[DEBUG] 'timestamp' column converted to datetime successfully. Sample values:")
            #print(df['timestamp'].head())  # Log les premières valeurs pour vérifier la conversion
        except Exception as e:
            print(f"[ERROR] Conversion failed for 'timestamp' column: {e}")
            return None

        # Trier par timestamp pour s'assurer de l'ordre chronologique (du plus ancien au plus récent)
        try:
            df = df.sort_values(by='timestamp').reset_index(drop=True)
            #print(f"[DEBUG] Sorted DataFrame by 'timestamp'. Sample values after sorting:")
            #print(df[['timestamp', 'close']].head())  # Affichage après tri pour vérifier l'ordre
        except Exception as e:
            print(f"[ERROR] Error during sorting by 'timestamp': {e}")
            return None

        # Conversion des colonnes 'close' et 'volume' en données numériques pour éviter les erreurs de type
        try:
            df['close'] = pd.to_numeric(df['close'], errors='coerce')
            df['volume'] = pd.to_numeric(df['volume'], errors='coerce')
            if df[['close', 'volume']].isnull().values.any():
                print(f"[WARNING] Some NaN values were found after numeric conversion in 'close' or 'volume'.")
        except Exception as e:
            print(f"[ERROR] Error during numeric conversion for 'close' or 'volume' columns for {symbol}: {e}")
            return None

        # Vérification des valeurs NaN dans l'ensemble du DataFrame
        if df.isnull().values.any():
            print(f"[WARNING] Data for {symbol} contains NaN values. Please verify data integrity.")
            print(f"[DEBUG] DataFrame with NaN values:\n{df[df.isnull().any(axis=1)]}")

        # Stocker les données dans le cache
        CACHE[cache_key] = {
            'data': df,
            'timestamp': current_time
        }
        print(f"[LOG] Data successfully cached for {symbol}")

        # Vérification finale du DataFrame avant de le retourner
        if df.empty:
            print(f"[ERROR] DataFrame for {symbol} is empty after processing. Please verify data retrieval.")
            return None

        return df  # Retourne le DataFrame contenant les chandeliers

    except Exception as e:
        print(f"[ERROR] Erreur lors de la récupération des données pour {symbol}: {e}")
        return None  # Retourne None en cas d'erreur

# Fonction pour obtenir le solde USDT disponible sur le compte de cross margin
def get_available_capital(currency='USDT'):
    try:
        # Obtenir les informations sur le compte de cross margin (v3)
        margin_account = margin_client.get_margin_account()  # Mise à jour pour utiliser le compte cross margin v3

        # Log la réponse complète pour voir ce qui est renvoyé par l'API
        # print(f"[DEBUG] Réponse complète du compte de marge: {json.dumps(margin_account, indent=4)}")

        # Accéder directement à la liste des comptes
        if 'accounts' in margin_account and isinstance(margin_account['accounts'], list):
            accounts = margin_account['accounts']
            for account in accounts:
                # Vérifier que l'élément est un dictionnaire et que les clés requises sont présentes
                if isinstance(account, dict) and account.get('currency') == currency:
                    # Vérifier si la clé 'availableBalance' existe et est correcte
                    available_balance_str = account.get('availableBalance')
                    if available_balance_str is not None:
                        try:
                            available_balance = float(available_balance_str)
                            #print(f"[DEBUG] Solde disponible pour {currency}: {available_balance} USDT")
                            return available_balance
                        except ValueError:
                            print(f"[ERROR] Impossible de convertir le solde disponible en float : {available_balance_str}")
                            return 0.0
                    else:
                        print(f"[DEBUG] La clé 'availableBalance' n'a pas été trouvée pour {currency}")
                        return 0.0
        else:
            print("[ERROR] 'accounts' n'est pas une liste ou est introuvable dans la réponse.")

        # Retourner 0 si aucune correspondance n'est trouvée
        return 0.0

    except Exception as e:
        print(f"[ERROR] Erreur lors de la récupération du solde disponible : {e}")
        return 0.0

# Fonction pour définir le levier de marge sur le compte cross margin via l'API v3
def set_margin_leverage(symbol, leverage, is_isolated=False):
    try:
        params = {
            'leverage': leverage,
            'marginModel': 'cross' if not is_isolated else 'isolated'
        }

        # Faire une requête PUT pour définir le levier via l'API v3
        response = trade_client._request('POST', '/api/v3/position/update-user-leverage', params=params)
        #print(f"[INFO] Réponse de la mise à jour du levier pour {symbol}: {response}")

        if response.get('code') == '200000':
            print(f"[INFO] Le levier pour la paire {symbol} a été configuré à {leverage}x.")
        else:
            print(f"[ERROR] Impossible de définir le levier: {response}")
    except Exception as e:
        print(f"[ERROR] Erreur lors de la configuration du levier : {e}")


# Définir le levier global à utiliser
LEVERAGE = 5

def calculate_trade_allocation(symbol):
    """
    Calcule l'allocation de capital pour un trade, en tenant compte du levier et du capital disponible.
    :param symbol: Le symbole du trade (ex. 'BNB-USDT').
    :return: Allocation calculée pour le trade en USDT.
    """
    # Définir le levier pour ce symbole avant de calculer l'allocation
    set_margin_leverage(symbol, LEVERAGE)

    # Récupérer le capital disponible en USDT
    available_usdt = get_available_capital('USDT')

    # Log du solde récupéré pour le débogage
    if available_usdt is None:
        print("[LOG] Le solde disponible est nul, impossible de lancer un trade.")
        return 10  # Définit un minimum par défaut

    print(f"[DEBUG] Solde récupéré pour le calcul de l'allocation : {available_usdt} USDT")

    # Si le capital disponible est insuffisant pour le minimum requis
    if available_usdt < 10:
        print("[LOG] Le solde disponible est insuffisant pour lancer un trade (minimum 10 USDT). Utilisation de 10 USDT par défaut.")
        available_usdt = 10  # Définit un minimum par défaut

    # Calculer le capital total disponible après application du levier
    leveraged_capital = available_usdt * LEVERAGE
    print(f"[DEBUG] Capital total après application d'un levier de {LEVERAGE}x : {leveraged_capital} USDT")

    # Calcul de l'allocation en utilisant un pourcentage (30%) du capital après levier
    allocation_per_trade = leveraged_capital * ALLOCATION_PER_TRADE

    # Vérifier si l'allocation est suffisante pour lancer un trade
    if allocation_per_trade < 10:
        print(f"[LOG] Allocation calculée ({allocation_per_trade} USDT) insuffisante pour lancer un trade. Utilisation de 10 USDT par défaut.")
        allocation_per_trade = 10  # Définit un minimum par défaut

    print(f"[DEBUG] Allocation par trade pour {symbol} : {allocation_per_trade} USDT")
    return round(allocation_per_trade, 2)

# Step sizes connus pour les tailles d'ordres de chaque symbole et devise
step_size_mapping = {
    'ETH': 0.0000001,  # Step size pour les ordres ETH
    'BNB': 0.0001,     # Step size pour les ordres BNB
    'SOL': 0.0001,
    'USDT': 0.01,      # Step size pour les ordres USDT
    'BNB-USDT': 0.0001,
    'ETH-USDT': 0.0000001,
    'SOL-USDT': 0.0001
}

def get_step_size(symbol):
    """
    Récupère le step size pour un symbole ou une devise.
    :param symbol: Le symbole ou la devise, ex. 'BNB', 'BNB-USDT'.
    :return: Le step size associé, ou une erreur si non trouvé.
    """
    step_size = step_size_mapping.get(symbol)
    if step_size is None:
        print(f"[ERROR] Step size introuvable pour le symbole ou devise '{symbol}'. Vérifiez 'step_size_mapping'.")
        raise ValueError(f"Step size non défini pour {symbol}")
    print(f"[DEBUG] Step size récupéré pour '{symbol}': {step_size}")
    return step_size

# Incréments de prix connus pour chaque symbole et devise
price_increment_mapping = {
    'ETH': 0.01,       # Incrément de prix pour ETH
    'BNB': 0.001,      # Incrément de prix pour BNB
    'SOL': 0.001,
    'USDT': 0.01,      # Incrément de prix pour USDT
    'BNB-USDT': 0.001, # Incrément de prix pour la paire BNB-USDT
    'ETH-USDT': 0.01,  # Incrément de prix pour la paire ETH-USDT
    'SOL-USDT': 0.001
}

# Fonction pour arrondir un prix en fonction de l'incrément
def round_price(price, symbol):
    """
    Arrondir le prix au multiple le plus proche de l'incrément de prix défini pour le symbole.
    :param price: Le prix original à arrondir.
    :param symbol: Le symbole du trading pair, ex. 'BNB-USDT'.
    :return: Le prix arrondi respectant l'incrément.
    """
    increment = price_increment_mapping.get(symbol, 0.01)  # Par défaut, utiliser 0.01 si non défini
    print(f"[LOG] Rounding price {price} with increment {increment}")
    
    # Calcul de l'arrondi
    decimal_places = max(0, int(-math.log10(increment)))
    rounded_price = math.floor(price / increment) * increment
    rounded_price = round(rounded_price, decimal_places)

    print(f"[LOG] Rounded price: {rounded_price}")
    return rounded_price

def get_symbol_to_usdt_rate(symbol, trading_api):
    """
    Récupérer le taux de conversion entre un symbole (par exemple, BNB) et USDT.
    :param symbol: Le symbole de la devise (ex. 'BNB')
    :param trading_api: Instance de l'API pour récupérer les informations de marché
    :return: Taux de conversion entre symbol et USDT, ou None en cas d'erreur
    """
    try:
        # Construire la paire symbol-USDT
        pair = f"{symbol}-USDT"
        print(f"[DEBUG] Tentative de récupération du taux pour la paire {pair}...")

        # Appeler l'API pour obtenir les informations du ticker
        ticker = market_client.get_ticker(pair)

        # Vérifier si les données sont valides
        if ticker and 'price' in ticker:
            rate = round_price(float(ticker['price']), pair)  # Utilisation de round_price pour l'arrondi
            print(f"[INFO] Taux pour {pair} récupéré avec succès : {rate}")
            return rate
        else:
            print(f"[ERROR] Données du ticker invalides ou clé 'price' manquante pour {pair}: {ticker}")
            return None
    except Exception as e:
        print(f"[ERROR] Erreur lors de la récupération du taux pour {symbol}-USDT : {e}")
        return None

import inspect

def round_quantity(quantity, step_size):
    """
    Arrondir la quantité au multiple le plus proche du step_size.
    :param quantity: La quantité originale à arrondir.
    :param step_size: La taille de pas autorisée par la paire de trading.
    :return: La quantité arrondie respectant le step_size.
    """
    # Identifier la fonction appelante
    caller = inspect.stack()[1]
    caller_name = caller.function

    # Log détaillé pour indiquer l'origine de l'appel
    print(f"[LOG] round_quantity() appelé par '{caller_name}' avec quantity={quantity} et step_size={step_size}")
    
    step_size = float(step_size)
    if step_size <= 0:
        print(f"[ERROR] Step size invalide : {step_size}")
        return quantity

    # Nombre de décimales basé sur la taille du pas
    decimal_places = max(0, int(-math.log10(step_size)))

    # Arrondi vers le bas en fonction du step size
    rounded_quantity = math.floor(quantity / step_size) * step_size
    rounded_quantity = round(rounded_quantity, decimal_places)

    # Log du résultat après arrondi
    print(f"[LOG] Rounded quantity: {rounded_quantity} (Appelé par '{caller_name}')")
    return rounded_quantity

import uuid  # Pour générer un identifiant client unique

class MarginData(KucoinBaseRestApi):
    def __init__(self, api_key, api_secret, passphrase):
        super().__init__(api_key, api_secret, passphrase)
        self.api_key = api_key
        self.api_secret = api_secret
        self.passphrase = passphrase

    def request(self, method, endpoint, params=None):
        """
        Effectue une requête API avec la méthode HTTP et les paramètres spécifiés.
        """
        try:
            return super()._request(method, endpoint, params=params)
        except Exception as e:
            print(f"[ERROR] Erreur lors de la requête à l'API KuCoin : {e}")
            return None

    # Step sizes connus pour les tailles d'ordres de chaque symbole et devise
    step_size_mapping = {
    'ETH': 0.0000001,  # Step size pour les ordres ETH
    'BNB': 0.0001,     # Step size pour les ordres BNB
    'SOL': 0.0001,
    'USDT': 0.01,      # Step size pour les ordres USDT
    'BNB-USDT': 0.0001,
    'ETH-USDT': 0.0000001,
    'SOL-USDT': 0.0001
}

    def place_margin_order(self, symbol, side, order_type='market', price=None, size=None, funds=None, clientOid=None, stopPrice=None, **kwargs):
        """
        Place un ordre de marge pour le cross margin trading sur KuCoin.
        """
        global db_connection

        # Vérification de la connexion à la base de données
        if 'db_connection' not in globals() or db_connection is None:
            print("[ERROR] La connexion à la base de données n'est pas initialisée.")
            return

        # Générer un clientOid unique si aucun n'est fourni
        if not clientOid:
            clientOid = str(uuid.uuid4())

        print(f"[DEBUG] Début de place_margin_order pour {symbol}, Type: {order_type}, Side: {side}")
        print(f"[DEBUG] Paramètres initiaux : price={price}, size={size}, funds={funds}, stopPrice={stopPrice}")

        # Obtenir le step_size pour le symbole
        step_size = get_step_size(symbol)
        if not step_size:
            print(f"[ERROR] Step size introuvable pour {symbol}.")
            return
        print(f"[DEBUG] Step size récupéré pour {symbol} : {step_size}")

        # Construire les paramètres de base pour la requête
        params = {
            'symbol': symbol,
            'side': side,
            'clientOid': clientOid,
            'type': order_type,
            'marginModel': 'cross',
            'autoBorrow': kwargs.get('autoBorrow', True),
            'autoRepay': kwargs.get('autoRepay', True)
        }

        # Configuration pour les ordres limit et stop-limit
        if order_type in ['limit', 'stop-limit']:
            if not price or not size:
                raise ValueError("[ERREUR] Pour un ordre 'limit' ou 'stop-limit', 'price' et 'size' doivent être spécifiés.")
            params.update({
                'price': str(round_price(float(price), symbol)),
                'size': str(round_quantity(float(size), step_size))
            })
            print(f"[DEBUG] Prix arrondi : {params['price']}, Taille arrondie : {params['size']}")
            if order_type == 'stop-limit':
                if not stopPrice:
                    raise ValueError("[ERREUR] Pour un ordre 'stop-limit', 'stopPrice' doit être spécifié.")
                params.update({
                    'stop': 'loss',  # Toujours définir le stop comme 'loss'
                    'stopPrice': str(round_price(float(stopPrice), symbol))
                })
                print(f"[DEBUG] StopPrice arrondi pour 'stop-limit' : {params['stopPrice']}")

        # Configuration pour les ordres market
        elif order_type == 'market':
            if side == 'buy':
                if not funds:
                    raise ValueError("[ERREUR] Pour un ordre 'market buy', 'funds' doit être spécifié.")
                params['funds'] = str(funds)
            elif side == 'sell':
                if not size:
                    raise ValueError("[ERREUR] Pour un ordre 'market sell', 'size' doit être spécifié.")
                params['size'] = str(round_quantity(float(size), step_size))
            print(f"[DEBUG] Paramètres pour 'market' : {params}")

        # Validation finale pour éviter les erreurs inattendues
        if order_type not in ['limit', 'stop-limit', 'market']:
            print(f"[ERROR] Type d'ordre non valide : {order_type}")
            return

        # Mise à jour avec les kwargs supplémentaires
        if kwargs:
            params.update(kwargs)
            print(f"[DEBUG] Mise à jour des paramètres avec kwargs : {kwargs}")

        print(f"[DEBUG] Paramètres finaux pour la requête : {params}")

        # Envoi de la requête à l'API
        try:
            response = self._request('POST', '/api/v1/margin/order', params=params)
            print(f"[DEBUG] Réponse brute de l'API lors du placement d'ordre : {response}")

            if response.get('orderId'):
                print(f"[INFO] Ordre placé avec succès. Order ID: {response['orderId']}")
                return response
            else:
                print(f"[ERROR] L'ordre n'a pas pu être placé correctement. Réponse brute : {response}")
                return None
        except Exception as e:
            print(f"[ERROR] Erreur lors de la requête pour placer un ordre : {e}")
            raise e

    def get_borrowed(self):
        """
        Récupérer les informations sur les emprunts en cours.
        """
        try:
            # Requête à l'API
            response = self._request('GET', '/api/v1/margin/account', params={})
        
            # Validation de la réponse
            if 'accounts' in response:
                accounts = response['accounts']  # Accéder directement aux comptes
            
                # Liste pour stocker les emprunts actifs
                borrowed = []
            
                for acc in accounts:
                    currency = acc.get('currency')
                    liability = float(acc.get('liability', 0))
                    available_balance = float(acc.get('availableBalance', 0))
                
                    # Si un emprunt est actif (liability > 0)
                    if liability > 0:
                        borrowed.append({
                            'currency': currency,
                            'liability': liability,
                            'availableBalance': available_balance,
                            'totalBalance': float(acc.get('totalBalance', 0)),
                            'maxBorrowSize': float(acc.get('maxBorrowSize', 0)),
                        })
            
                # Log des emprunts trouvés
                if borrowed:
                    print(f"[INFO] Emprunts récupérés avec succès : {borrowed}")
                else:
                    print("[INFO] Aucun emprunt actif trouvé.")
            
                return borrowed
            else:
                # Log pour les réponses inattendues
                print(f"[ERREUR] Réponse inattendue de l'API : {response}")
                return []
    
        except Exception as e:
            # Log pour les exceptions
            print(f"[ERREUR] Erreur lors de la récupération des emprunts : {e}")
            return []

    def borrow(self, currency, size, step_size, time_in_force='IOC'):
        """
        Effectuer un emprunt sur le compte cross margin trading avec arrondi basé sur les exigences de précision.
        """
        if currency == 'USDT':
            size = round(size)  # Précision de 1 pour l'USDT (valeurs entières uniquement)
        elif currency == 'BNB':
            size = round(size, 3)  # Précision à 0.1 pour BNB
            if size < 0.001:  # Si la taille est inférieure à la précision minimale
                print(f"[INFO] Emprunt ignoré : taille {size} BNB inférieure à la précision minimale (0.1).")
                return None
        elif currency == 'SOL':
            size = round(size, 3)  # Précision à 0.1 pour SOL
            if size < 0.001:  # Si la taille est inférieure à la précision minimale
                print(f"[INFO] Emprunt ignoré : taille {size} SOL inférieure à la précision minimale (0.1).")
                return None
        elif currency == 'ETH':
            size = round(size, 4)  # Précision à 0.01 pour ETH
            if size < 0.0001:  # Si la taille est inférieure à la précision minimale
                print(f"[INFO] Emprunt ignoré : taille {size} ETH inférieure à la précision minimale (0.01).")
                return None
        else:
            size = round_quantity(size, step_size)  # Précision basée sur step_size pour les autres devises

        params = {
            'currency': currency,
            'size': size,
            'isIsolated': False,  # Cross margin uniquement
            'timeInForce': time_in_force
        }

        # Ajout d'un log avant la requête
        print(f"[DEBUG] Préparation de la requête d'emprunt : {params}")

        try:
            response = self._request('POST', '/api/v3/margin/borrow', params=params)

            # Ajouter un log brut de la réponse pour diagnostic
            print(f"[DEBUG] Réponse brute de l'API lors de l'emprunt : {response}")

            # Vérification corrigée : succès si 'orderNo' et 'actualSize' sont présents
            if 'orderNo' in response and float(response.get('actualSize', 0)) > 0:
                print(f"[INFO] Emprunt réussi : {response['actualSize']} {currency}")
                return response
            else:
                print(f"[ERREUR] Échec de l'emprunt : {response.get('msg', 'Aucun message')}")
                return None
        except Exception as e:
            print(f"[ERREUR] Erreur lors de l'emprunt : {e}")
            return None

def repay_and_convert_to_usdt(symbol, client_oid):
    """
    Rembourse les emprunts liés au symbole spécifié et convertit les fonds restants en USDT.
    """
    print(f"\n[INFO] 🔄 Début du remboursement et conversion en USDT pour {symbol} (Client OID: {client_oid})")

    try:
        base_currency = symbol.split('-')[0]  # Exemple : BNB pour BNB-USDT
        quote_currency = symbol.split('-')[1]  # Exemple : USDT pour BNB-USDT
        
        # Étape 1 : Vérification des emprunts pour le symbole
        borrowed_info = margin_data.get_borrowed()
        
        for borrow in borrowed_info:
            currency = borrow.get('currency')
            liability = float(borrow.get('liability', 0))
            available_balance = float(borrow.get('availableBalance', 0))

            if currency == base_currency and liability > 0:
                print(f"[INFO] 🔍 Emprunt détecté pour {currency}: Liability = {liability}, Disponible = {available_balance}")

                # Étape 2 : Remboursement de l'emprunt
                repay_amount = min(liability, available_balance)
                
                if repay_amount > 0:
                    params = {
                        'currency': currency,
                        'size': str(repay_amount),
                        'isIsolated': False  # Marge croisée
                    }

                    print(f"[INFO] 🔄 Remboursement de {repay_amount} {currency} en cours...")
                    response = margin_data._request('POST', '/api/v3/margin/repay', params=params)

                    if response.get('orderNo') and float(response.get('actualSize', 0)) > 0:
                        print(f"[SUCCESS] ✅ Remboursement de {repay_amount} {currency} réussi (Order ID: {response['orderNo']})")
                    else:
                        print(f"[ERROR] ❌ Échec du remboursement pour {currency}. Détails : {response}")
                else:
                    print(f"[WARNING] 🚫 Pas assez de {currency} disponible pour remboursement.")
        
        # Étape 3 : Vérifier s'il reste des fonds en base_currency et les convertir en USDT
        amount_to_convert = get_available_capital(base_currency)

        if amount_to_convert > 0:
            print(f"[INFO] 🔄 Conversion de {amount_to_convert} {base_currency} en {quote_currency} en cours...")

            # Placer un ordre de vente pour convertir en USDT
            sell_order_params = {
                'symbol': symbol,
                'side': 'sell',
                'type': 'market',
                'size': str(amount_to_convert),
                'clientOid': f"{client_oid}",
                'marginModel': 'cross',
                'autoRepay': True
            }

            response = margin_data.request('POST', '/api/v1/orders', params=sell_order_params)

            if response.get('orderId'):
                print(f"[SUCCESS] ✅ Conversion réussie : {amount_to_convert} {base_currency} vendu pour {quote_currency} (Order ID: {response['orderId']})")
            else:
                print(f"[ERROR] ❌ Échec de la conversion en {quote_currency}. Détails : {response}")
        else:
            print(f"[INFO] ✅ Aucun {base_currency} à convertir. Déjà en {quote_currency}.")

    except Exception as e:
        print(f"[ERROR] ❌ Erreur lors du remboursement et de la conversion pour {symbol} : {e}")

# Création de l'instance MarginData
margin_data = MarginData(api_key=KUCOIN_API_KEY, api_secret=KUCOIN_API_SECRET, passphrase=KUCOIN_API_PASSPHRASE)

# Stratégie 1: MACD
def strategy_macd(df):
    print("Début de la stratégie 1 MACD")

    # Calcul du MACD, de la ligne signal et de l'histogramme
    macd = ta.macd(df['close'], fast=12, slow=26, signal=9)

    # Extraction des valeurs MACD
    df['macd_line'] = macd['MACD_12_26_9']       # Ligne MACD
    df['macd_signal'] = macd['MACDs_12_26_9']    # Ligne Signal
    df['macd_hist'] = macd['MACDh_12_26_9']      # Histogramme MACD

    # Dernier prix de clôture
    last_close = df['close'].iloc[-1]

    # Vérification des valeurs calculées pour MACD
    print(f"MACD Ligne: {df['macd_line'].iloc[-1]}")
    print(f"MACD Signal: {df['macd_signal'].iloc[-1]}")
    print(f"MACD Histogram: {df['macd_hist'].iloc[-1]}")

    # Détection des signaux d'achat ou de vente via MACD
    position = None

    # Test Mode // Trade en continue
    #if df['macd_line'].iloc[-1] > df['macd_signal'].iloc[-1] and df['macd_hist'].iloc[-1] > 0:
    #   position = 'BUY'

    #elif df['macd_line'].iloc[-1] < df['macd_signal'].iloc[-1] and df['macd_hist'].iloc[-1] < 0:
    #    position = 'SELL'

    # Mode Croisement utilisé une fois bot pret !! 
    # Signal d'achat (BUY) : MACD croise au-dessus du Signal + Histogramme devient positif
    if df['macd_line'].iloc[-2] < df['macd_signal'].iloc[-2] and df['macd_line'].iloc[-1] > df['macd_signal'].iloc[-1] and df['macd_hist'].iloc[-1] > 0:
        position = 'BUY'
        print("Signal détecté : BUY")

    # Signal de vente (SELL) : MACD croise en dessous du Signal + Histogramme devient négatif
    elif df['macd_line'].iloc[-2] > df['macd_signal'].iloc[-2] and df['macd_line'].iloc[-1] < df['macd_signal'].iloc[-1] and df['macd_hist'].iloc[-1] < 0:
        position = 'SELL'
        print("Signal détecté : SELL")

    else:
        print("Aucun signal détecté pour la stratégie MACD")
        return None  # Pas de signal, donc pas de TP à appliquer

    # Calcul des Take Profits en fonction de la position détectée
    if position == 'BUY':
        tp1 = last_close * 1.03  # TP1 : +3%
        tp2 = last_close * 1.05  # TP2 : +5%
        tp3 = last_close * 1.07  # TP3 : +7%
        print(f"Take Profit niveaux pour BUY: TP1={tp1}, TP2={tp2}, TP3={tp3}")

    elif position == 'SELL':
        tp1 = last_close * 0.97  # TP1 : -3%
        tp2 = last_close * 0.95  # TP2 : -5%
        tp3 = last_close * 0.93  # TP3 : -7%
        print(f"Take Profit niveaux pour SELL: TP1={tp1}, TP2={tp2}, TP3={tp3}")

    # Retourne le signal et les Take Profits associés
    return {'position': position, 'tp1': tp1, 'tp2': tp2, 'tp3': tp3}

def place_stop_limit_order(symbol, side, stop_price, size, clientOid, **kwargs):
    """
    Place un ordre stop-limit via l'API v1 dans la section Margin Cross.
    :param symbol: Le symbole de trading (ex: 'BNB-USDT').
    :param side: 'buy' ou 'sell'.
    :param stop_price: Le prix de déclenchement du stop-limit.
    :param size: Taille de la position.
    :param clientOid: Identifiant unique pour le trade.
    :param kwargs: Paramètres supplémentaires à passer à l'API (ex: autoRepay).
    :return: Réponse de l'API.
    """
    try:
        print(f"[DEBUG] Début du placement d'un ordre stop-limit pour {symbol}.")
        print(f"[DEBUG] Paramètres initiaux : stop_price={stop_price}, size={size}, clientOid={clientOid}")

        # Détection du bon type de stop pour éviter l'exécution immédiate
        stop_type = 'loss' if side == 'sell' else 'entry'

        # 🔹 Calcul de la marge de sécurité de 0.3%
        limit_price = stop_price * 0.997 if side == 'sell' else stop_price * 1.003

        # 🔹 Appliquer l'arrondi et l'incrément correct sur le limit_price
        limit_price = round_price(limit_price, symbol)

        # Paramètres pour l'ordre stop-limit
        params = {
            'symbol': symbol,
            'side': side,
            'clientOid': clientOid,
            'type': 'limit',
            'stop': stop_type,
            'stopPrice': str(stop_price),
            'price': str(limit_price),
            'size': str(size),
            'tradeType': 'MARGIN_TRADE',
            'marginModel': 'cross',
            'autoRepay': True
        }

        print(f"[DEBUG] Paramètres transmis à l'API pour stop-limit : {params}")

        # Envoi de la requête à l'API
        response = margin_data.request('POST', '/api/v1/stop-order', params=params)

        print(f"[DEBUG] Réponse brute de l'API pour l'ordre stop-limit : {response}")
        return response
    except Exception as e:
        print(f"[ERROR] Erreur lors du placement de l'ordre stop-limit pour {symbol}: {e}")
        return None

def place_initial_sl_order(symbol, position, entry_price, size, clientOid):
    """
    Place un ordre Stop-Loss initial basé sur le prix d'entrée en utilisant l'API v1.
    """
    try:
        print(f"[DEBUG] Début du placement de l'ordre Stop-Loss pour {symbol}.")
        print(f"[DEBUG] Position: {position}, Entry Price: {entry_price}, Size: {size}, ClientOid: {clientOid}")

        # Vérifier si le size est en BNB/ETH ou en USDT
        base_symbol = symbol.split('-')[0]
        print(f"[DEBUG] Base Symbol pour {symbol} : {base_symbol}")
        print(f"[DEBUG] Le size est supposé être en {base_symbol}. Taille reçue : {size}")

        # Calcul du Stop-Loss avec la bonne direction
        if position == 'BUY':
            stop_price = entry_price * 0.97  # SL en dessous du prix d'entrée (-3%)
            stop_side = 'sell'  # Si achat, le SL est une vente
        else:
            stop_price = entry_price * 1.03  # SL au-dessus du prix d'entrée (+3%)
            stop_side = 'buy'  # Si vente, le SL est un achat

        stop_price = round_price(stop_price, symbol)
        print(f"[DEBUG] Calcul du Stop-Loss : Stop Price (arrondi) = {stop_price}")

        # Récupérer le step_size
        step_size = get_step_size(symbol)
        print(f"[DEBUG] Step size pour {symbol} : {step_size}")

        # Arrondir la taille pour respecter le step_size
        sl_size = round_quantity(size, step_size)
        print(f"[DEBUG] Taille arrondie pour Stop-Loss : {sl_size} {base_symbol}")

        # Appeler la fonction place_stop_limit_order avec les bons paramètres
        sl_order = place_stop_limit_order(
            symbol=symbol,
            side=stop_side,  # Correction : on met bien 'buy' pour un trade SELL
            stop_price=stop_price,
            size=sl_size,
            clientOid=f"{clientOid}-SL",
            autoRepay=True
        )

        # Vérifier la réponse de l'API
        if sl_order and 'orderId' in sl_order:
            print(f"[INFO] SL initial placé avec succès pour {symbol}. Order ID: {sl_order['orderId']}")
            return stop_price
        else:
            print(f"[ERROR] Échec du placement du SL initial pour {symbol}. Réponse : {sl_order}")
            return None

    except Exception as e:
        print(f"[ERROR] Erreur lors du placement du SL initial pour {symbol} : {e}")
        return None

def cancel_sl_order(symbol, client_oid, suffix):
    """
    Annule un ordre Stop-Loss (`-SL`, `-SN`, `-SF`).
    """
    try:
        sl_orders = fetch_active_sl_orders_kucoin()
        order_to_cancel = next((order for order in sl_orders if order.get('clientOid') == f"{client_oid}-{suffix}"), None)

        if order_to_cancel:
            cancel_response = margin_data.request('DELETE', '/api/v1/stop-order/cancelOrderByClientOid', 
                                                  params={'clientOid': f"{client_oid}-{suffix}", 'symbol': symbol})

            if cancel_response and cancel_response.get('cancelledOrderId'):
                print(f"[INFO] SL {suffix} annulé avec succès pour {symbol}.")
                return True
            else:
                print(f"[ERROR] Échec de l'annulation du SL {suffix} pour {symbol}.")
                return False

        print(f"[WARNING] Aucun SL {suffix} trouvé pour {symbol}.")
        return False

    except Exception as e:
        print(f"[ERROR] Erreur lors de l'annulation du SL {suffix} pour {symbol}: {e}")
        return False

def place_new_sl_order(symbol, clientOid, sl_price, side, size, suffix):
    """
    Place un nouvel ordre Stop-Loss avec un prix défini.
    `suffix` : 'SN' pour TP1 atteint (placé à entry_price), 'SF' pour TP2 atteint (placé à TP1).
    """
    try:
        print(f"[DEBUG] Début du placement du nouvel ordre Stop-Loss pour {symbol}.")
        print(f"[DEBUG] Position: {side}, SL Price: {sl_price}, Size: {size}, ClientOid: {clientOid}-{suffix}")

        stop_side = 'sell' if side.lower() == 'buy' else 'buy'
        base_symbol = symbol.split('-')[0]
        size_in_base_currency = size / sl_price if side.lower() == 'buy' else size

        print(f"[DEBUG] Taille en {base_symbol} pour le SL ({suffix}): {size_in_base_currency}")

        stop_price = round_price(sl_price, symbol)  # Utilise sl_price au lieu de entry_price
        step_size = get_step_size(symbol)
        sl_size = round_quantity(size_in_base_currency, step_size)

        print(f"[DEBUG] Taille finale pour SL ({suffix}): {sl_size}, Prix: {stop_price}")

        # Envoi de l'ordre avec autoRepay
        sl_order = place_stop_limit_order(
            symbol=symbol,
            side=stop_side,
            stop_price=stop_price,
            size=sl_size,
            clientOid=f"{clientOid}-{suffix}",
            autoRepay=True
        )

        if sl_order and 'orderId' in sl_order:
            print(f"[INFO] SL {suffix} placé avec succès pour {symbol}. Order ID: {sl_order['orderId']}")
            return stop_price
        else:
            print(f"[ERROR] Échec du placement du SL {suffix} pour {symbol}. Réponse : {sl_order}")
            return None

    except Exception as e:
        print(f"[ERROR] Erreur lors du placement du SL {suffix} pour {symbol} : {e}")
        return None

def check_order_status(symbol, client_oid, order_type):
    """
    Vérifie si un ordre TP1, TP2, TP3, SL, SN ou SF est encore actif.
    """
    try:
        if order_type in ["TP1", "TP2", "TP3"]:
            response = trade_client.get_order_list(status='active', symbol=symbol, tradeType='MARGIN_TRADE')
            active_orders = response.get('items', [])

            for order in active_orders:
                if order.get('clientOid') == f"{client_oid}-{order_type}":
                    return True
            return False

        elif order_type in ["SL", "SN", "SF"]:
            sl_orders = fetch_active_sl_orders_kucoin()
            return any(order.get('clientOid') == f"{client_oid}-{order_type}" for order in sl_orders)

        else:
            print(f"[WARNING] Type d'ordre non reconnu : {order_type}")
            return False

    except Exception as e:
        print(f"[ERROR] Erreur lors de la vérification de l'état de {order_type} pour {symbol}: {e}")
        return False

def mark_new_sl_in_db(client_oid, suffix):
    """
    Met à jour la base de données avec le nouveau Stop-Loss (`-SN` ou `-SF`).
    """
    try:
        cursor = db_connection.cursor()
        cursor.execute("""
            UPDATE trades 
            SET new_sl_placed = TRUE, sl = %s
            WHERE clientoid = %s;
        """, (f"{client_oid}-{suffix}", client_oid))
        
        db_connection.commit()
        cursor.close()
        print(f"[INFO] La base de données a été mise à jour : nouveau SL ({suffix}) placé pour {client_oid}")

    except Exception as e:
        print(f"[ERROR] Erreur lors de la mise à jour de la base pour {client_oid} : {e}")
        db_connection.rollback()

def mark_trade_closed_in_db(client_oid):
    """
    Met à jour la base de données pour indiquer qu'un trade est clôturé.
    """
    try:
        cursor = db_connection.cursor()
        cursor.execute("""
            UPDATE trades SET status = 'closed' WHERE clientoid = %s;
        """, (client_oid,))
        db_connection.commit()
        cursor.close()
        print(f"[INFO] ✅ Trade marqué comme clôturé en base pour {client_oid}.")

    except Exception as e:
        print(f"[ERROR] ❌ Erreur lors de la mise à jour de la base pour {client_oid} : {e}")
        db_connection.rollback()

def cancel_tp_sl_orders(symbol, client_oid):
    """
    Annule tous les ordres TP et SL/SN actifs pour un trade donné.
    """
    try:
        print(f"🔄 [INFO] Récupération des ordres actifs avant annulation pour {symbol}...")

        # Récupérer les TP actifs via l'API standard
        response = trade_client.get_order_list(status='active', symbol=symbol, tradeType='MARGIN_TRADE')
        active_orders = response.get('items', [])

        if not active_orders:
            print(f"[INFO] Aucun ordre TP actif trouvé pour {symbol}.")
        else:
            print(f"[DEBUG] 📊 Ordres TP actifs récupérés : {active_orders}")

        # Récupérer les SL/SN actifs via la fonction dédiée
        sl_orders = fetch_active_sl_orders_kucoin()
        print(f"[DEBUG] 📊 Ordres SL/SN/SF actifs récupérés : {sl_orders}")

        # Annuler les TP1, TP2, TP3
        for tp in ["TP1", "TP2", "TP3"]:
            tp_order = next((order for order in active_orders if order.get('clientOid') == f"{client_oid}-{tp}"), None)

            if tp_order:
                print(f"🔄 [INFO] Tentative d'annulation de {tp} pour {symbol} (Client OID: {client_oid}-{tp})...")
                try:
                    trade_client.cancel_order(tp_order['id'])
                    print(f"✅ [INFO] {tp} annulé avec succès pour {symbol}.")
                except Exception as e:
                    print(f"[ERROR] ❌ Erreur lors de l'annulation de {tp} pour {symbol}: {e}")
            else:
                print(f"[INFO] Aucun {tp} actif trouvé pour {symbol}.")

        # Annuler les SL et SN
        for sl_variant in [f"{client_oid}-SL", f"{client_oid}-SN", f"{client_oid}-SF"]:
            sl_order_found = next((order for order in sl_orders if order.get('clientOid') == sl_variant), None)


            if sl_order_found:
                print(f"🔄 [INFO] Tentative d'annulation de {sl_variant} pour {symbol}...")

                try:
                    # Utilisation de la bonne API pour annuler l'ordre SL/SN via clientOid
                    cancel_response = margin_data.request(
                        'DELETE', 
                        '/api/v1/stop-order/cancelOrderByClientOid', 
                        params={'clientOid': sl_variant, 'symbol': symbol}
                    )

                    if cancel_response and cancel_response.get('cancelledOrderId'):
                        print(f"✅ [INFO] {sl_variant} annulé avec succès pour {symbol}.")
                    else:
                        print(f"❌ [ERROR] Échec de l'annulation de {sl_variant} pour {symbol}. Réponse : {cancel_response}")

                except Exception as e:
                    print(f"[ERROR] ❌ Erreur lors de l'annulation de {sl_variant} pour {symbol}: {e}")

            else:
                print(f"[INFO] Aucun ordre {sl_variant} actif trouvé pour {symbol}.")

    except Exception as e:
        print(f"[ERROR] ❌ Erreur générale lors de l'annulation des TP/SL pour {symbol}: {e}")

def place_tp_orders(symbol, position, entry_price, allocation_in_usdt, tp_levels, clientOid):
    """
    Place les ordres Take Profit (TP) et gère les retraits partiels avec auto-repay.

    :param symbol: Le symbole du trade, ex. 'ETH-USDT'.
    :param position: La position ('BUY' ou 'SELL').
    :param entry_price: Le prix d'entrée de la position.
    :param allocation_in_usdt: Allocation totale pour le trade (en USDT).
    :param tp_levels: Liste des niveaux TP [tp1, tp2, tp3].
    :param clientOid: Identifiant unique pour ce trade.
    """
    try:
        print(f"[DEBUG] Placement des ordres Take Profit pour {symbol} avec TP niveaux: {tp_levels}.")
        print(f"[DEBUG] Position: {position}, Entry Price: {entry_price}, Allocation: {allocation_in_usdt} USDT")

        # Récupérer le step_size pour le symbole
        step_size = get_step_size(symbol)
        print(f"[DEBUG] Step size récupéré pour {symbol}: {step_size}")

        # Déterminer le sens de la clôture
        side = 'sell' if position == 'BUY' else 'buy'

        # Répartition des pourcentages pour les TP
        tp_percentages = [0.5, 0.5, 1.0]  # Répartition des retraits par TP

        # Si position BUY, convertir allocation en USDT en ETH/BNB
        if position == 'BUY':
            allocation_in_symbol = allocation_in_usdt / entry_price
            print(f"[DEBUG] Allocation convertie pour BUY : {allocation_in_symbol} {symbol.split('-')[0]}")
        else:
            allocation_in_symbol = allocation_in_usdt  # Allocation déjà en ETH/BNB pour SELL

        remaining_allocation = allocation_in_symbol

        for i, tp_price in enumerate(tp_levels):
            if tp_price is None:
                print(f"[INFO] TP{i+1} non défini, il sera ignoré.")
                continue

            print(f"[DEBUG] Calcul pour TP{i+1}:")

            # Taille en ETH/BNB pour ce TP
            tp_size = remaining_allocation * tp_percentages[i]

            # Respecter le step size
            tp_size = round_quantity(tp_size, step_size)
            remaining_allocation -= tp_size  # Mettre à jour l'allocation restante

            print(f"  [DEBUG] TP Size pour TP{i+1}: {tp_size} {symbol.split('-')[0]}")

            # Arrondir le prix au format requis
            tp_price = round_price(tp_price, symbol)
            print(f"  [DEBUG] TP Price arrondi pour TP{i+1}: {tp_price}")

            # Vérification de la validité de la taille
            if tp_size * tp_price < 0.1:  # Vérifier que l'ordre vaut au moins 0.1 USDT
                print(f"[ERROR] Taille ou montant trop faible pour TP{i+1} ({tp_size * tp_price} USDT). Ignoré.")
                continue

            # Placer l'ordre limite pour le Take Profit
            tp_order = margin_data.place_margin_order(
                symbol=symbol,
                side=side,
                order_type='limit',
                price=str(tp_price),
                size=str(tp_size),
                marginModel='cross',
                clientOid=f"{clientOid}-TP{i+1}",
                autoRepay=True
            )

            if tp_order and 'orderId' in tp_order:
                print(f"[INFO] Ordre TP{i+1} placé avec succès pour {symbol} au prix {tp_price} pour {tp_size} unités.")
            else:
                print(f"[ERROR] L'ordre TP{i+1} pour {symbol} n'a pas pu être placé. Réponse : {tp_order}")

    except Exception as e:
        print(f"[ERROR] Erreur lors du placement des ordres TP pour {symbol}: {e}")

def check_macd_reversal(symbol, client_oid, side):
    """
    Vérifie si un trade doit être fermé en raison d'un croisement inverse de la MACD.
    :param symbol: Symbole du trade (ex: 'BNB-USDT')
    :param client_oid: ID du trade pour l'identification
    :param side: 'BUY' ou 'SELL' selon la position du trade
    :return: True si un croisement inverse est détecté, sinon False
    """
    print(f"[INFO] Vérification du croisement MACD pour {symbol} (Client OID: {client_oid})")

    # 🔹 Récupération des données de marché en 8H pour recalculer la MACD
    df = get_kucoin_data(symbol, '8hour')
    if df is None or df.empty:
        print(f"[ERROR] Impossible de récupérer les données de marché pour {symbol}.")
        return False  # Pas de données, on ne peut pas vérifier

    # 🔹 Recalcul de la MACD
    macd = ta.macd(df['close'], fast=12, slow=26, signal=9)
    df['macd_line'] = macd['MACD_12_26_9']
    df['macd_signal'] = macd['MACDs_12_26_9']

    # 🔹 Vérification du croisement sur les 2 dernières bougies
    macd_before = df['macd_line'].iloc[-2]
    macd_now = df['macd_line'].iloc[-1]
    signal_before = df['macd_signal'].iloc[-2]
    signal_now = df['macd_signal'].iloc[-1]

    print(f"[DEBUG] MACD Avant: {macd_before}, Maintenant: {macd_now}")
    print(f"[DEBUG] Signal Avant: {signal_before}, Maintenant: {signal_now}")

    # 🔹 Détection du croisement inverse
    if side == 'BUY' and macd_before > signal_before and macd_now < signal_now:
        print(f"[INFO] 🚨 MACD croise à la baisse ! Fermeture du trade BUY {client_oid}.")
        return True

    if side == 'SELL' and macd_before < signal_before and macd_now > signal_now:
        print(f"[INFO] 🚨 MACD croise à la hausse ! Fermeture du trade SELL {client_oid}.")
        return True

    return False  # Aucun croisement inverse détecté

def detect_trade_signal(symbol, strategies, active_trades):
    """
    Détecte les signaux de trading pour un symbole donné en utilisant les stratégies spécifiées.
    :param symbol: Symbole à analyser, ex. 'BNB-USDT'.
    :param strategies: Liste des stratégies à appliquer.
    :param active_trades: Liste des trades actifs (TRADES_RUNNING).
    :return: Liste des signaux détectés.
    """
    detected_signals = []
    print(f"--- Analyse des signaux pour {symbol} ---")

    # ✅ 1️⃣ Vérification du nombre de trades actifs (en priorité via TRADES_RUNNING)
    total_active_trades = len(TRADES_RUNNING)  # Nombre de trades en mémoire

    try:
        db_cursor = db_connection.cursor()
        db_cursor.execute("SELECT COUNT(*) FROM trades WHERE status = 'open';")
        num_trades_in_db = db_cursor.fetchone()[0]
        db_cursor.close()
    except Exception as e:
        print(f"[ERROR] Impossible de vérifier les trades en base : {e}")
        num_trades_in_db = 0  # Sécurité

    # Prend le MAX des deux valeurs pour éviter des bugs si un des deux systèmes est faux
    total_active_trades = max(total_active_trades, num_trades_in_db)

    if total_active_trades >= MAX_TRADES:
        print(f"[INFO] Limite de {MAX_TRADES} trades atteinte ({total_active_trades} en cours). Aucun signal ne sera traité.")
        return detected_signals

    # ✅ 2️⃣ Récupération des données de marché
    df = get_kucoin_data(symbol, '8hour')
    if df is None or df.empty:
        print(f"[ERROR] Données de marché indisponibles pour {symbol}.")
        return detected_signals

    # ✅ 3️⃣ Parcourir les stratégies pour détecter les signaux
    for strategy_function in strategies:
        strategy_name = strategy_function.__name__
        print(f"--- Application de la stratégie {strategy_name} pour {symbol} ---")

        # ✅ Vérifier si un trade actif existe déjà pour cette stratégie sur ce symbole
        already_active = any(
            trade['strategy'] == strategy_name and trade['symbol'] == symbol
            for trade in TRADES_RUNNING.values()
        )

        # ✅ Vérifier aussi en base de données
        try:
            db_cursor = db_connection.cursor()
            db_cursor.execute("""
                SELECT COUNT(*) FROM trades 
                WHERE symbol = %s AND strategy_used = %s AND status = 'open';
            """, (symbol, strategy_name))
            db_trades_count = db_cursor.fetchone()[0]
            db_cursor.close()
        except Exception as e:
            print(f"[ERROR] Erreur lors de la vérification des trades actifs en base : {e}")
            db_trades_count = 0  # Sécurité pour éviter un bug

        if already_active or db_trades_count > 0:
            print(f"[INFO] Un trade actif existe déjà pour {strategy_name} sur {symbol}.")
            continue  # Skip cette stratégie

        # ✅ 4️⃣ Appliquer la stratégie et détecter les signaux
        trade_signal = strategy_function(df)
        if trade_signal:
            print(f"[INFO] Signal détecté avec {strategy_name} pour {symbol}: {trade_signal}")
            detected_signals.append({
                'symbol': symbol,
                'strategy': strategy_name,
                'position': trade_signal['position'],
                'entry_price': get_current_price(symbol),
                'tp1': trade_signal['tp1'],
                'tp2': trade_signal['tp2'],
                'tp3': trade_signal['tp3']
            })
        else:
            print(f"[INFO] Aucun signal détecté avec {strategy_name} pour {symbol}.")

    return detected_signals

def execute_trade(signal):  
    """
    Exécute un trade basé sur un signal détecté.
    :param signal: Dictionnaire contenant les détails du signal.
    """

    global TRADES_RUNNING, NUM_TRADES_RUNNING

    symbol = signal['symbol']
    position = signal['position']
    entry_price = float(signal['entry_price'])
    tp1 = float(signal['tp1'])
    tp2 = float(signal['tp2'])
    tp3 = float(signal['tp3'])
    strategy = signal['strategy']

    # Étape 1 : Définir le levier
    try:
        print(f"[INFO] Définition du levier pour {symbol} à {LEVERAGE}x.")
        set_margin_leverage(symbol, LEVERAGE)
    except Exception as e:
        print(f"[ERROR] Impossible de définir le levier pour {symbol}. Erreur : {e}")
        return

    # Étape 3 : Calcul de l'allocation
    try:
        allocation_per_trade = calculate_trade_allocation(symbol)
        print(f"[DEBUG] Allocation initiale calculée : {allocation_per_trade} USDT.")
    except Exception as e:
        print(f"[ERROR] Erreur lors du calcul de l'allocation pour {symbol}. Erreur : {e}")
        return

    # Étape 4 : Emprunt si nécessaire
    try:
        currency = symbol.split('-')[1] if position == 'BUY' else symbol.split('-')[0]
        print(f"[DEBUG] Emprunt nécessaire pour {currency} avec taille {allocation_per_trade} USDT.")

        if position == 'SELL':
            rate = get_symbol_to_usdt_rate(currency, trading_api=margin_data)
            if not rate:
                print(f"[ERROR] Impossible de récupérer le taux pour {currency}-USDT. Trade annulé.")
                return
            allocation_per_trade = allocation_per_trade / rate
            print(f"[DEBUG] Allocation ajustée pour emprunt en {currency}: {allocation_per_trade} {currency}.")

        step_size = get_step_size(currency)
        if not step_size:
            print(f"[ERROR] Step size introuvable pour {currency}. Emprunt annulé.")
            return

        adjusted_size = round_quantity(allocation_per_trade, step_size)
        print(f"[DEBUG] Taille ajustée pour l'emprunt : {adjusted_size} {currency}.")

        response = margin_data.borrow(currency, adjusted_size, step_size)
        print(f"[DEBUG] Réponse brute d'emprunt : {response}")
    except Exception as e:
        print(f"[ERROR] Erreur lors de l'emprunt pour {symbol}: {e}")
        return

    # Étape 5 : Envoi de l'ordre de trade
    try:
        order = None
        clientOid = str(uuid.uuid4())

        if position == 'BUY':
            print(f"[DEBUG] Envoi d'un ordre BUY pour {symbol} avec {allocation_per_trade} USDT.")
            order = margin_data.place_margin_order(
                symbol=symbol,
                side='buy',
                order_type='market',
                funds=str(allocation_per_trade),
                clientOid=clientOid,
                marginModel='cross',
                autoBorrow=True
            )
        elif position == 'SELL':
            print(f"[DEBUG] Envoi d'un ordre SELL pour {symbol} avec {adjusted_size} {currency}.")
            order = margin_data.place_margin_order(
                symbol=symbol,
                side='sell',
                order_type='market',
                size=str(adjusted_size),
                clientOid=clientOid,
                marginModel='cross',
                autoBorrow=True
            )

        print(f"[DEBUG] Réponse brute lors du placement de l'ordre : {order}")
        if order and 'orderId' in order:
            print(f"[INFO] Ordre placé avec succès pour {symbol}: {order['orderId']}")
            NUM_TRADES_RUNNING += 1

            # ✅ Enregistrement immédiat du trade en base après exécution de l'ordre
            try:
                cursor = db_connection.cursor()
                cursor.execute("""
                    INSERT INTO trades (symbol, side, strategy_used, entry_price, tp1, tp2, tp3, orderid, clientoid, size, leverage, status, timestamp)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'open', NOW())
                    ON CONFLICT (orderid) DO UPDATE
                    SET status = EXCLUDED.status, entry_price = EXCLUDED.entry_price, size = EXCLUDED.size;
                """, (symbol, position, strategy, entry_price, tp1, tp2, tp3, order['orderId'], clientOid, adjusted_size, LEVERAGE))
                
                db_connection.commit()
                cursor.close()
                print(f"✅ [INFO] Trade immédiatement enregistré en base pour {symbol} (OID: {clientOid})")

            except Exception as e:
                print(f"[ERROR] ❌ Erreur d'insertion immédiate du trade {clientOid} en base : {e}")
                db_connection.rollback()

        # ✅ Placement des ordres Take Profit
        print(f"[DEBUG] Placement des ordres Take Profit pour {symbol}.")
        place_tp_orders(symbol, position, entry_price, allocation_per_trade, [tp1, tp2, tp3], clientOid)

        # ✅ Placement de l'ordre Stop Loss initial et enregistrement en base
        print(f"[DEBUG] Placement de l'ordre Stop Loss initial pour {symbol}.")
        size = adjusted_size if position == 'SELL' else allocation_per_trade / entry_price
        current_sl = place_initial_sl_order(
            symbol=symbol,
            position=position,
            entry_price=entry_price,
            size=size,
            clientOid=f"{clientOid}",
        )

        # ✅ Mettre à jour le Stop Loss en base immédiatement après son placement
        if current_sl:
            try:
                cursor = db_connection.cursor()
                cursor.execute("""
                    UPDATE trades SET sl = %s WHERE clientoid = %s;
                """, (current_sl, clientOid))
                db_connection.commit()
                cursor.close()
                print(f"✅ [INFO] Stop Loss mis à jour en base pour {symbol} avec SL: {current_sl}")
            except Exception as e:
                print(f"[ERROR] ❌ Erreur lors de la mise à jour du Stop Loss en base pour {clientOid}: {e}")
                db_connection.rollback()

        # ✅ Enregistrement du trade dans TRADES_RUNNING
        TRADES_RUNNING[clientOid] = {
            'symbol': symbol,
            'position': position,
            'entry_price': entry_price,
            'current_sl': current_sl,
            'tp1': tp1,
            'tp2': tp2,
            'tp3': tp3,
            'tp1_hit': False,
            'tp2_hit': False,
            'order_id': order['orderId'],
            'clientOid': clientOid,
            'strategy': strategy
        }

    except Exception as e:
        print(f"[ERROR] Erreur lors de l'exécution du trade pour {symbol}: {e}")

    # ✅ Envoi d'un message Telegram après l'exécution du trade
    trade_message = (
        f"📢 *Nouveau Trade Actif !*\n"
        f"🔹 Clientoid: `{clientOid}`\n"
        f"🔹 Symbole: `{symbol}`\n"
        f"🔹 Stratégie: `{strategy}`\n"
        f"🔹 Position: `{position}`\n"
        f"🔹 Prix d'entrée: `{entry_price}`\n"
        f"🔹 Taille: `{adjusted_size}`\n"
        f"🎯 TP1: `{tp1}` | TP2: `{tp2}` | TP3: `{tp3}`\n"
        f"🛑 SL: `{current_sl}`\n"
    )
    send_telegram_message(trade_message)

def log_trades_from_db():
    """
    Affiche les enregistrements actuels de la table trades pour vérifier la bonne insertion
    de toutes les informations critiques pour la gestion des trades.
    """
    try:
        if 'db_connection' not in globals() or db_connection is None:
            print("[ERROR] ❌ La connexion à la base de données n'est pas active.")
            return

        cursor = db_connection.cursor()
        cursor.execute("""
            SELECT clientoid, symbol, strategy_used, entry_price, size, tp1, tp2, tp3, sl, leverage, status
            FROM trades ORDER BY id DESC;
        """)
        trades = cursor.fetchall()

        print("\n📊 [INFO] Vérification détaillée des enregistrements en base :")
        inactive_count = 0

        for trade in trades:
            clientOid, symbol, strategy, entry_price, size, tp1, tp2, tp3, sl, leverage, status = trade

            print(f"🔹 {clientOid} | {symbol} | Strategy: {strategy} | Entry Price: {entry_price} | "
                  f"Size: {size} | TP1: {tp1} | TP2: {tp2} | TP3: {tp3} | SL: {sl} | Leverage: {leverage}x | Status: {status}")

            if status is None or status != "open":
                inactive_count += 1

        if inactive_count > 0:
            print(f"⚠️ [WARNING] Il reste {inactive_count} trades inactifs dans la base de données !")

        cursor.close()
    except Exception as e:
        print(f"[ERROR] ❌ Impossible de récupérer les trades de la base de données : {e}")

def finalize_iteration():
    """
    Fonction principale pour finaliser l'itération du bot de trading.
    Vérifie l'état des TP et SL/SN pour ajuster ou clôturer les trades en conséquence.
    """
    try:
        print("[INFO] Début de la vérification des trades en cours...")

        # 🔹 Étape 1 : Récupérer les trades en cours depuis la base
        cursor = db_connection.cursor()
        cursor.execute("""
            SELECT symbol, clientoid, entry_price, side, size, new_sl_placed, tp1, tp2, tp3, sl, tp1_hit, tp2_hit, tp3_hit, status
            FROM trades 
            WHERE status = 'open';
        """)
        current_trades = cursor.fetchall()
        cursor.close()

        if not current_trades:
            print("[INFO] Aucun trade en cours.")
            return

        # 🔄 Parcours des trades en cours
        for trade in current_trades:
            symbol, client_oid, entry_price, side, size, new_sl_placed, tp1, tp2, tp3, sl, tp1_hit, tp2_hit, tp3_hit, status = trade
            print(f"[DEBUG] Vérification du trade en cours : {symbol} (Client OID: {client_oid})")

            # ✅ 🔹 Étape 3 : Vérification des ordres actifs (TP1, TP2, TP3 et SL/SN)
            tp1_active = check_order_status(symbol, client_oid, "TP1")
            tp2_active = check_order_status(symbol, client_oid, "TP2")
            tp3_active = check_order_status(symbol, client_oid, "TP3")
            sl_active = check_order_status(symbol, client_oid, "SL")  # Vérifie SL
            sn_active = check_order_status(symbol, client_oid, "SN")  # Vérifie SN
            sf_active = check_order_status(symbol, client_oid, "SF")

            print(f"[INFO] Statut des ordres pour {symbol} (Client OID: {client_oid}):")
            print(f"       - TP1 actif : {tp1_active}")
            print(f"       - TP2 actif : {tp2_active}")
            print(f"       - TP3 actif : {tp3_active}")
            print(f"       - SL actif : {sl_active}")
            print(f"       - SN actif : {sn_active}")
            print(f"       - SF actif : {sf_active}")

            # 🔹 Étape 4 : Vérification du croisement MACD pour fermer un trade immédiatement
            if check_macd_reversal(symbol, client_oid, side):
                print(f"[INFO] ❌ MACD inversion détectée pour {symbol} (Client OID: {client_oid}). Fermeture du trade.")

                # 🔄 Étape 6 : Annuler tous les ordres restants (TP et SL/SN)
                cancel_tp_sl_orders(symbol, client_oid)

                # 🔄 Étape 6.5 : Rembourser les emprunts et convertir en USDT
                repay_and_convert_to_usdt(symbol, client_oid)

                # 🔄 Étape 7 : Marquer le trade comme clôturé en base de données
                mark_trade_closed_in_db(client_oid)

                # 🔔 Envoi du message Telegram pour notifier la clôture du trade
                closure_message = (
                    f"📉 *Trade Clôturé !*\n"
                    f"🚨 *MACD inversion détectée !*\n"
                    f"🔹 Clientoid: `{client_oid}`\n"
                    f"🔹 Symbole: `{symbol}`\n"
                )
                send_telegram_message(closure_message)
                fetch_active_trades_kucoin()
                continue  # Passer au trade suivant

            # 🔹 Étape 5 : Vérifier si le trade doit être clôturé
            if not tp3_active or (not sl_active and not sn_active and not sf_active):
                print(f"[INFO] 🛑 Trade à clôturer détecté pour {symbol} (Client OID: {client_oid}).")

                # Déterminer la raison de la clôture
                if not tp3_active:
                    closure_reason = "🎯 *Take Profit 3 atteint !*"
                elif not sl_active:
                    closure_reason = "🛑 *Stop-Loss déclenché !*"
                elif not sn_active:
                    closure_reason = "⚠️ *Sécurité SN déclenchée !*"
                elif not sf_active:
                    closure_reason = "⚠️ *Sécurité SN déclenchée !*"
                else:
                    closure_reason = "❓ *Raison inconnue*"

                # 🔄 Étape 6 : Annuler tous les ordres restants (TP et SL/SN) AVANT de marquer comme clôturé
                cancel_tp_sl_orders(symbol, client_oid)

                # 🔄 Étape 6.5 : Rembourser les emprunts et convertir en USDT
                repay_and_convert_to_usdt(symbol, client_oid)

                # 🔄 Étape 7 : Marquer le trade comme clôturé en base de données
                mark_trade_closed_in_db(client_oid)

                # Envoi du message Telegram pour notifier de la clôture
                closure_message = (
                    f"📉 *Trade Clôturé !*\n"
                    f"{closure_reason}\n"
                    f"🔹 Clientoid: `{client_oid}`\n"
                    f"🔹 Symbole: `{symbol}`\n"
                )
                send_telegram_message(closure_message)
                fetch_active_trades_kucoin()
                continue  # Passer au trade suivant

            # Vérification des états des ordres
            if sn_active or sf_active:
                print(f"[INFO] -SN ou -SF déjà actif pour {symbol}, aucune action nécessaire.")
            else:
                if not tp1_active:
                    # Annuler SL initial si toujours actif
                    if check_order_status(symbol, client_oid, "SL"):
                        if cancel_sl_order(symbol, client_oid, "SL"):
                            print(f"[INFO] SL initial annulé pour {symbol}.")
                    # Placer le SL -SN
                    new_sl_price = place_new_sl_order(symbol, client_oid, entry_price, side, size / 2, 'SN')
                    if new_sl_price:
                        mark_new_sl_in_db(client_oid, 'SN')
                        # Envoi d'un message Telegram pour TP1 atteint
                        send_telegram_message(
                            f"🎯 *TP1 atteint !*\n"
                            f"🔹 Clientoid: `{client_oid}`\n"
                            f"🔹 Symbole: `{symbol}`\n"
                        )                  
                    continue

            if not tp2_active and sn_active:
                if cancel_sl_order(symbol, client_oid, "SN"):
                    print(f"[INFO] -SN annulé pour {symbol}, placement de -SF.")
                    
                    # 🔹 Modification : Utilisation de tp1 au lieu de entry_price
                    final_sl_price = place_new_sl_order(symbol, client_oid, tp1, side, size / 4, 'SF')

                    if final_sl_price:
                        mark_new_sl_in_db(client_oid, 'SF')
                        # Envoi d'un message Telegram pour TP2 atteint
                        send_telegram_message(
                            f"🎯 *TP2 atteint !*\n"
                            f"🔹 Clientoid: `{client_oid}`\n"
                            f"🔹 Symbole: `{symbol}`\n"
                        )                  
                continue

            if sf_active:
                print(f"[INFO] -SF actif pour {symbol}, aucune action supplémentaire.")

            continue  # Passer au trade suivant

    except Exception as e:
        print(f"[ERROR] ❌ Erreur lors de la finalisation de l'itération: {e}")

# Boucle principale pour exécuter le bot
def run_bot():
    """
    Boucle principale du bot de trading. Détecte les signaux, exécute les trades,
    et finalise les itérations.
    """
    symbols = ['BNB-USDT', 'ETH-USDT', 'SOL-USDT']  # Symboles à trader
    strategies = [strategy_macd]  # Stratégies disponibles

    print("Bot démarré. En attente des conditions de trading...")

    while True:
        try:
            # Synchroniser les trades actifs avec KuCoin
            fetch_active_trades_kucoin()
            
            # Parcourir les symboles et détecter les signaux
            for symbol in symbols:
                print(f"--- Début de l'analyse pour {symbol} ---")

                # Détection des signaux pour ce symbole
                signals = detect_trade_signal(symbol, strategies, TRADES_RUNNING)

                # Exécution des trades basés sur les signaux détectés
                for signal in signals:
                    execute_trade(signal)

                print(f"--- Fin de l'analyse pour {symbol} ---")

            # Finaliser l'itération (remboursement des emprunts)
            finalize_iteration()

            # Attendre 10 minutes avant le prochain cycle
            print("Attente de 10 minutes avant de relancer l'analyse...")
            time.sleep(600)

        except Exception as e:
            error_message = (
                f"⚠️ *Erreur critique détectée !*\n"
                f"Le bot a rencontré un problème et doit s'arrêter.\n"
                f"🔹 Détails de l'erreur : `{str(e)}`"
            )
            send_telegram_message(error_message)
            print(f"[ERROR] {error_message}")

            # Attendre 1 minute avant de réessayer
            print("Attente de 1 minute avant de réessayer...")
            time.sleep(60)

# Exécution du bot
if __name__ == "__main__":
    initialize_database()
    log_trades_from_db()
    print("Démarrage du bot...")
    run_bot()