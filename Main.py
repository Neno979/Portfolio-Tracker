from dotenv import load_dotenv
from flask import Flask, render_template, request, redirect, flash, make_response, url_for, Blueprint
from models import Coin, Portfolio, User, Basket, db
import requests
import uuid
import hashlib
import os


main = Blueprint('main', __name__)
load_dotenv()

#creating function with optional argument(config)which is None by default if nothing is entered
def create_app(config=None):
    app = Flask(__name__)
    DATABASE_URL = os.getenv("DATABASE_URL")
    app.config["SQLALCHEMY_DATABASE_URI"] = DATABASE_URL
    app.config['SECRET_KEY'] = os.getenv("SECRET_KEY", "secret")
    app.config['SQLALCHEMY_DATABASE_URI'] = DATABASE_URL

    if config:
        app.config.update(config)

    db.init_app(app)
    with app.app_context():
        db.create_all()
    app.register_blueprint(main)
    return app

#app.config['TEMPLATES_AUTO_RELOAD'] = True

@main.route("/")
def index():


    theads = ["#", "Price", "M.Cap.", "24hVol.", "24h%"]
    api_key = os.getenv("COINRANKING_API_KEY")
    url = "https://api.coinranking.com/v2/coins?limit=100&referenceCurrencyUuid=5k-_VTxqtCEI"
    headers = {"x-access-token": api_key}
    max_pages = 2
    next_page = ""
    Coin.query.delete()
    for page in range(max_pages):
        response = requests.get(url+next_page, headers=headers)
        print(response.headers.get("X-RateLimit-Limit-Second"))
        print(response.headers.get("X-RateLimit-Remaining-Second"))
        data = response.json()
        coins_data = data['data']['coins']


        for coin_data in coins_data:
            new_coin = Coin(
                uuid=str(coin_data['uuid']),
                rank=int(coin_data['rank']),
                name=coin_data['name'],
                symbol=coin_data['symbol'],
                price=float(coin_data['price']),
                mcap=float(coin_data['marketCap']),
                volume=float(coin_data['24hVolume']),
                change=float(coin_data['change'])
            )
            db.session.add(new_coin)
        pagination = data['pagination']
        if not pagination.get('hasNextPage'):
            break
        next_page = '&cursor=' + pagination['nextCursor']
    db.session.commit()

    coins = Coin.query.order_by(Coin.rank).all()

    session_token = request.cookies.get("session_token")

    if session_token:
        user = User.query.filter_by(session_token=session_token).first()
        if user:
            return redirect("/portfolio")
    return render_template("index.html", theads = theads, coins = coins)

@main.route("/portfolio" , methods=["GET", "POST"])
def portfolio():
    # Get session_token from cookie
    session_token = request.cookies.get("session_token")
    if not session_token:
        flash("Please login first!", "warning")
        return redirect("/sign-in")
    user = User.query.filter_by(session_token=session_token).first()
    if not user:
        flash("Please login first!", "warning")
        return redirect("/sign-in")

    # Get user's all portfolio transactions
    holdings = Portfolio.query.filter_by(user_id=user.id).all()

    #initiate dictionary for storing all data
    coin_data ={}
    for holding in holdings:
        symbol = holding.coin.symbol
        #add values for each coin first time in loop as dictionary in dictionary
        if symbol not in coin_data:
            coin_data[symbol] = {
                "total_quantity": 0,
                "total_paid": 0,
            }
        coin_data[symbol]["total_quantity"] += holding.quantity
        coin_data[symbol]["total_paid"] += holding.total_paid

    #initiate list for storing final data
    portfolio_data = []
    total_value = 0
    total_paid_all = 0
    for symbol, data in coin_data.items():
        current_coin = Coin.query.filter_by(symbol=symbol).first()
        current_value = 0
        if current_coin:
            if data["total_quantity"] == 0:
                avg_buy_price = 0
            else:
                avg_buy_price = data["total_paid"] / data["total_quantity"]

            current_value = data["total_quantity"] * current_coin.price
            profit_loss = current_value - data["total_paid"]
            total_quantity = data["total_quantity"]
            portfolio_data.append({
                "symbol": symbol,
                "avg_buy_price": avg_buy_price,
                "price": current_coin.price,
                "profit_loss": profit_loss,
                "value": current_value,
                "quantity": total_quantity,
            })
        total_value += current_value
        total_paid_all += data["total_paid"]
    if total_paid_all == 0:
        profit_loss_all = 0
        profit_loss_perc = 0
    else:
        profit_loss_all = total_value - total_paid_all
        profit_loss_perc = (profit_loss_all/total_paid_all) * 100

    theads = ["Coin", "buy price", "current price", "profit /loss", "value", "quantity"]
    return render_template("portfolio.html", theads = theads, username=user.username, session_token=session_token, portfolio=portfolio_data,
                           total_v=total_value, total_pl=profit_loss_all, total_pl_perc=profit_loss_perc)

@main.route("/sign-in" , methods=["GET", "POST"])
def sign_in():
    if request.method == "POST":
        email = request.form.get("input_email")
        password = request.form.get("input_password")

        # find user by email
        user = User.query.filter_by(email=email).first()

        hashed_input = hashlib.sha256(password.encode()).hexdigest()

        # check if mail exist and pass is correct
        if user and user.password == hashed_input:

            # create session token and store it in DB
            session_token = str(uuid.uuid4())
            user.session_token = session_token
            db.session.commit()

            # create response with redirect
            response = make_response(redirect("/portfolio"))

            # set cookie
            response.set_cookie("session_token", session_token , httponly=True, samesite="strict", max_age=60*60*24*365 )
            flash("login successful!", "success")
            return response
        else:
            # one generic message for both fields for better safety
            flash("  Email or password is invalid!", "danger")
            return render_template("signin.html")

    session_token = request.cookies.get("session_token")
    if session_token:
        user = User.query.filter_by(session_token=session_token).first()
        if user:
            return redirect("/portfolio")
    return render_template("signin.html")

@main.route("/sign-up" , methods=["GET", "POST"])
def sign_up():
    if request.method == "POST":
        username = request.form.get("input_username")
        email = request.form.get("input_email")
        password = request.form.get("input_password")
        confirm = request.form.get("confirm_password")
        print("{0} : {1} : {2} : {3} ".format(username, email, password, confirm))

        # 1. Check if all fields are filled
        if not username or not email or not password or not confirm:
            flash("  All fields are required!", "danger")
            return render_template("signup.html")

        # 2. Check if passwords match
        elif password != confirm:
            flash("  Passwords don't match!", "danger")
            return render_template("signup.html")

        # 3. Check if username already exists
        elif User.query.filter_by(username=username).first():
            flash("  Username already taken!", "danger")
            return render_template("signup.html")

        # 4. Check if email already exists
        elif User.query.filter_by(email=email).first():
            flash("  Email already registered!", "danger")
            return render_template("signup.html")
        else:
            hashed_pass = hashlib.sha256(password.encode()).hexdigest()
            users = User(username=username, email=email, password=hashed_pass)
            db.session.add(users)
            db.session.commit()
            flash("Account created successfully! You can sign in.", "success")
            return redirect("/sign-in")

    session_token = request.cookies.get("session_token")
    if session_token:
        user = User.query.filter_by(session_token=session_token).first()
        if user:
            return redirect("/portfolio")
    return render_template("signup.html")

@main.route("/sign-out")
def sign_out():

    # Get session_token from cookie
    session_token = request.cookies.get("session_token")

    # remove session_token from DB
    user = User.query.filter_by(session_token=session_token).first()
    if user:
        user.session_token = None
        db.session.commit()

    # create response with redirect
    response = make_response(redirect("/"))

    # delete cookie and redirect on index
    response.delete_cookie("session_token")
    flash("Sign out successful!", "success")
    return response

@main.route("/add-coin", methods=["GET", "POST"])
def add_coin():

    # Get session_token from cookie
    session_token = request.cookies.get("session_token")
    if not session_token:
        flash("Please login first!", "warning")
        return redirect("/sign-in")
    user = User.query.filter_by(session_token=session_token).first()
    if not user:
        flash("Please login first!", "warning")
        return redirect("/sign-in")

    # get all unique coins from user portfolio table
    unique_coins=Portfolio.query.filter_by(user_id=user.id).join(Coin).group_by(Coin.symbol).order_by(Portfolio.id).all()
    coin_number = len(unique_coins)
    #for coin in unique_coins:

    if coin_number == 50:
        flash("maximum coins reached!", "warning")
        return redirect("/portfolio")

    # get all coins from DB for dropdown
    available_coins = Coin.query.order_by(Coin.rank).limit(200).all()

    if request.method == "POST":
        coin_symbol = request.form.get("coin_symbol")
        quantity = request.form.get("quantity")
        total_paid = request.form.get("total_paid")
        transaction_type = request.form.get("transaction_type")
        in_basket = 'in_basket' in request.form


        # double check if fields are filled
        if not coin_symbol or not quantity or not total_paid:
            flash("All fields are required!", "danger")
            return render_template("addcoin.html", username=user.username, coins=available_coins)

        coin_symbol = coin_symbol.upper().strip()

        try:
            quantity = float(quantity)
            total_paid = float(total_paid)

            # check if both are positive numbers
            if quantity <= 0:
                flash("Quantity must be greater than zero!", "danger")
                return render_template("addcoin.html", username=user.username, coins=available_coins)

            if total_paid <= 0:
                flash("Total paid must be greater than zero!", "danger")
                return render_template("addcoin.html", username=user.username, coins=available_coins)

        except ValueError:
            flash("Please enter valid numbers!", "danger")
            return render_template("addcoin.html", username=user.username, coins=available_coins)

        # double check if coin exists in database
        coin = Coin.query.filter_by(symbol=coin_symbol).first()

        if not coin:
            flash(f"Coin {coin_symbol} not found in our database!", "danger")
            return render_template("addcoin.html", username=user.username, coins=available_coins)
        if transaction_type == "sell":
            quantity = -quantity
            total_paid = -total_paid

        # Add to portfolio and save to DB
        new_holding = Portfolio(
            user_id=user.id,
            coin_uuid=coin.uuid,
            quantity=quantity,
            total_paid=total_paid,
            transaction_type=transaction_type,
            in_basket=in_basket
        )
        db.session.add(new_holding)
        db.session.commit()

        if in_basket:
            existing_target = Basket.query.filter_by(user_id=user.id, coin_uuid=coin.uuid).first()
            if not existing_target:
                new_target = Basket(
                    user_id=user.id,
                    coin_uuid=coin.uuid,
                    target_perc=None
                )
                db.session.add(new_target)
                db.session.commit()


        # Calculate price per coin for display
        price_per_coin = total_paid / quantity

        # Check which button was clicked
        action = request.form.get("action")

        transaction_type = request.form.get("transaction_type")

        if action == "Sub_and_add":
            flash(f"Added {quantity} {coin_symbol} (${price_per_coin:,.2f}/coin)! Add another transaction.", "success")
            return render_template("addcoin.html", username=user.username, coins=available_coins, transaction_type=transaction_type)
        else:
            flash(f"Successfully added {quantity} {coin_symbol} to your portfolio!", "success")
            return redirect("/portfolio")

    return render_template("addcoin.html", coins = available_coins, username=user.username)

@main.route("/overview/<symbol>")
def overview(symbol):
    # Get session_token from cookie
    session_token = request.cookies.get("session_token")
    if not session_token:
        flash("Please login first!", "warning")
        return redirect("/sign-in")
    user = User.query.filter_by(session_token=session_token).first()
    if not user:
        flash("Please login first!", "warning")
        return redirect("/sign-in")

    # Get all transactions for this user
    all_transactions = (Portfolio.query.filter_by
                    (user_id=user.id).order_by
                        (Portfolio.id.desc()).all())

    # Get all transactions for this coin
    coin = Coin.query.filter_by(symbol=symbol.upper()).first()
    if not coin:
        return redirect("/portfolio")

    transactions = (Portfolio.query.filter_by
                    (user_id=user.id, coin_uuid=coin.uuid).order_by
                    (Portfolio.id.desc()).all())
    t_count = len(transactions)
    total_value = 0
    for tr in all_transactions:
        value = tr.quantity * tr.coin.price
        total_value += value
    # Get current price from DB
    current_coin = Coin.query.filter_by(symbol=symbol.upper()).first()

    # Calculate totals
    total_quantity = sum(t.quantity for t in transactions)
    total_paid = sum(t.total_paid for t in transactions)
    current_value = total_quantity * current_coin.price
    profit_loss = current_value - total_paid

    if total_paid == 0:
        profit_loss_pct = 0
    else:
        profit_loss_pct = (profit_loss / total_paid) * 100
    if total_quantity == 0:
        avg_price = 0
    else:
        avg_price = total_paid / total_quantity
    if total_value == 0:
        share = 0
    else:
        share = (current_value / total_value) * 100

    realized_gain = 0

    theads = ["quantity", "paid", "buy/sell", "action" ]
    return render_template("overview.html", theads=theads, username=user.username,
        session_token=session_token, transactions=transactions, symbol=coin.symbol.upper(),
        total_quantity=total_quantity,total_paid=total_paid, avg_price=avg_price, current_value=current_value,
        profit_loss = profit_loss, profit_loss_pct = profit_loss_pct, current_price=current_coin.price,
        share=share, realized_gain=realized_gain, t_count=t_count)

@main.route("/delete-transaction/<transaction_id>/<t_count>")
def delete_transaction(transaction_id, t_count):

    # Get session_token from cookie
    session_token = request.cookies.get("session_token")
    if not session_token:
        flash("Please login first!", "warning")
        return redirect("/sign-in")
    user = User.query.filter_by(session_token=session_token).first()
    if not user:
        flash("Please login first!", "warning")
        return redirect("/sign-in")

    delete_item = Portfolio.query.filter_by(id=transaction_id).first()
    in_basket_count = Portfolio.query.filter_by(user_id=user.id, coin_uuid=delete_item.coin_uuid, in_basket=1).all()
    count = len(in_basket_count)
    print("number on load is " + str(count))
    existing_target = Basket.query.filter_by(user_id=user.id, coin_uuid=delete_item.coin_uuid).first()

    print(delete_item)
    print(delete_item.coin.symbol)
    print(t_count)
    symbol = delete_item.coin.symbol
    db.session.delete(delete_item)

    if delete_item.in_basket:
        if count == 1:
            db.session.delete(existing_target)
    db.session.commit()

    flash(f"transaction deleted!", "success")
    if t_count == "1":

        return redirect("/portfolio")
    else:
        return redirect(url_for("main.overview", symbol=symbol))

@main.route("/edit-transaction/<transaction_id>", methods=["GET", "POST"])
def edit_transaction(transaction_id):

    # Get session_token from cookie
    session_token = request.cookies.get("session_token")
    if not session_token:
        flash("Please login first!", "warning")
        return redirect("/sign-in")
    user = User.query.filter_by(session_token=session_token).first()
    if not user:
        flash("Please login first!", "warning")
        return redirect("/sign-in")

    edit_item = Portfolio.query.filter_by(id=transaction_id).first()
    print(edit_item.in_basket)
    print(edit_item.coin.symbol)
    print(edit_item.coin_uuid)
    in_basket_count = Portfolio.query.filter_by(user_id=user.id, coin_uuid=edit_item.coin_uuid, in_basket=1).all()
    count = len(in_basket_count)
    print("number on load is " + str(count))
    existing_target = Basket.query.filter_by(user_id=user.id, coin_uuid=edit_item.coin_uuid).first()
    if existing_target:
     print(existing_target.coin_uuid)
    else:
        print("no coin")

    if request.method == "POST":

        quantity = request.form["quantity"]
        total_paid = request.form["total_paid"]
        transaction_type = request.form["transaction_type"]

        try:
            quantity = float(quantity)
            total_paid = float(total_paid)

            # check if both are positive numbers
            if quantity <= 0:
                flash("Quantity must be greater than zero!", "danger")
                return render_template("edittransaction.html", username=user.username,session_token=session_token, edit_item=edit_item)

            if total_paid <= 0:
                flash("Total paid must be greater than zero!", "danger")
                return render_template("edittransaction.html", username=user.username,session_token=session_token, edit_item=edit_item)

        except ValueError:
            flash("Please enter valid numbers!", "danger")
            return render_template("edittransaction.html", username=user.username,session_token=session_token, edit_item=edit_item)

        if transaction_type == "sell":
            edit_item.quantity = -quantity
            edit_item.total_paid =-total_paid
        else:
            edit_item.quantity = quantity
            edit_item.total_paid = total_paid

        edit_item.transaction_type = request.form["transaction_type"]
        edit_item.in_basket = 'in_basket' in request.form
        db.session.commit()

        if edit_item.in_basket:
            if not existing_target:
                new_target = Basket(
                    user_id=user.id,
                    coin_uuid=edit_item.coin_uuid,
                    target_perc=None
                )
                db.session.add(new_target)
                db.session.commit()
        else:
            print(count)
            if count == 1:
                print("in_basket"+ str(count))
                print(existing_target.coin_uuid)
                db.session.delete(existing_target)
                db.session.commit()
        flash(f"transaction successfully changed!", "success")
        return redirect(url_for("main.overview", symbol=edit_item.coin.symbol))

    edit_item = Portfolio.query.filter_by(id=transaction_id).first()
    form_quantity = abs(edit_item.quantity)
    form_total_paid = abs(edit_item.total_paid)
    return render_template("edittransaction.html", username=user.username, session_token=session_token, edit_item=edit_item, form_quantity=form_quantity, form_total_paid=form_total_paid)

@main.route("/basket" , methods=["GET", "POST"])
def basket():
    # Get session_token from cookie
    session_token = request.cookies.get("session_token")
    if not session_token:
        flash("Please login first!", "warning")
        return redirect("/sign-in")
    user = User.query.filter_by(session_token=session_token).first()
    if not user:
        flash("Please login first!", "warning")
        return redirect("/sign-in")

    # Get user's all portfolio transactions
    holdings = Portfolio.query.filter_by(user_id=user.id, in_basket=True).all()



    #initiate dictionary for storing all data
    coin_data ={}
    for holding in holdings:
        symbol = holding.coin.symbol
        #add values for each coin first time in loop as dictionary in dictionary
        if symbol not in coin_data:
            coin_data[symbol] = {
                "total_quantity": 0,
                "total_paid": 0,
            }
        coin_data[symbol]["total_quantity"] += holding.quantity
        coin_data[symbol]["total_paid"] += holding.total_paid

    #initiate list for storing final data
    portfolio_data = []
    total_value = 0
    total_paid_all = 0

    baskets = Basket.query.filter_by(user_id=user.id).join(Coin).all()
    target_perc = {b.coin.symbol: b.target_perc for b in baskets}

    for symbol, data in coin_data.items():
        current_coin = Coin.query.filter_by(symbol=symbol).first()
        current_value = 0
        if current_coin:
            avg_buy_price = data["total_paid"] / data["total_quantity"]
            current_value = data["total_quantity"] * current_coin.price
            profit_loss = current_value - data["total_paid"]
            total_quantity = data["total_quantity"]
            portfolio_data.append({
                "symbol": symbol,
                "avg_buy_price": avg_buy_price,
                "price": current_coin.price,
                "profit_loss": profit_loss,
                "value": current_value,
                "quantity": total_quantity,
                "target_perc": target_perc.get(symbol),
            })
        total_value += current_value
        total_paid_all += data["total_paid"]
    if total_paid_all == 0:
        profit_loss_all = 0
        profit_loss_perc = 0
    else:
        profit_loss_all = total_value - total_paid_all
        profit_loss_perc = (profit_loss_all/total_paid_all) * 100
    theads = ["Coin", "buy price", "current price", "Target %", "current %", "next buy"]
    return render_template("basket.html", theads = theads, username=user.username, session_token=session_token, portfolio=portfolio_data,
                           total_v=total_value, total_pl=profit_loss_all, total_pl_perc=profit_loss_perc, target_perc=target_perc, )

@main.route("/basket-target", methods=["GET", "POST"])
def basket_target():

    # Get session_token from cookie
    session_token = request.cookies.get("session_token")
    if not session_token:
        flash("Please login first!", "warning")
        return redirect("/sign-in")
    user = User.query.filter_by(session_token=session_token).first()
    if not user:
        flash("Please login first!", "warning")
        return redirect("/sign-in")

    baskets = Basket.query.filter_by(user_id=user.id).join(Coin).all()
    basket_data =[]
    total = 0
    for b in baskets:
        percent = b.target_perc
        if percent == None:
            percent = 0
        total += percent
        print("total", total)
        basket_data.append({
            "symbol": b.coin.symbol,
            "target_perc": percent,
        })
    print(basket_data)
    if request.method == "POST":
        total=0
        for key, value in request.form.items():
            # loop through every field submitted in the form,
            # one (name, value) pair at a time
            if key.startswith("target_") and value:
                symbol = key.replace("target_", "")
                try:
                    target_value = float(value)
                except ValueError:
                    continue
                coin = Coin.query.filter_by(symbol=symbol).first()
                if not coin:
                    continue
                    # if no matching coin was found, skip
                    # this field entirely
                existing_target = Basket.query.filter_by(user_id=user.id, coin_uuid=coin.uuid).first()
                # check if this user already has a saved target for this coin
                if existing_target:
                    existing_target.target_perc = target_value
                    # update the existing target's percentage
                else:
                    new_target = Basket(
                        user_id=user.id,
                        coin_uuid=coin.uuid,
                        target_perc=target_value
                    )
                    db.session.add(new_target)
                total += target_value
                print(total)
                db.session.commit()
        if not total == 100:
            flash("Total percentage is " + str(total) + " must be 100", "danger")
            return render_template("baskettarget.html", username=user.username, session_token=session_token, basket=basket_data, total_perc=total)
        else:
            flash(f"Basket targets are successfully updated!", "success")
            return redirect(url_for("main.basket"))

    return render_template("baskettarget.html", username=user.username, session_token=session_token, basket=basket_data, total=total)

app = create_app()
if __name__ == "__main__":
    app.run(debug=True)