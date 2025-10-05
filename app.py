import os
from flask import Flask, render_template, request, redirect, url_for, jsonify, flash
import sqlite3
from datetime import datetime, timedelta
import json

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'default-secret-for-local-dev')

# Database initialization
def init_db():
    conn = sqlite3.connect('finance_tracker.db')
    cursor = conn.cursor()
    
    # Create transactions table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            type TEXT NOT NULL,
            category TEXT NOT NULL,
            amount REAL NOT NULL,
            description TEXT,
            date DATE NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Create budgets table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS budgets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL UNIQUE,
            amount REAL NOT NULL,
            month INTEGER NOT NULL,
            year INTEGER NOT NULL
        )
    ''')
    
    conn.commit()
    conn.close()

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/dashboard')
def dashboard():
    conn = sqlite3.connect('finance_tracker.db')
    conn.row_factory = sqlite3.Row # Allows accessing columns by name
    cursor = conn.cursor()
    
    # Get current month data
    current_date = datetime.now()
    current_month = current_date.month
    current_year = current_date.year
    
    # Total income and expenses for current month
    cursor.execute('''
        SELECT type, SUM(amount) as total FROM transactions 
        WHERE strftime('%m', date) = ? AND strftime('%Y', date) = ?
        GROUP BY type
    ''', (f'{current_month:02d}', str(current_year)))
    
    monthly_summary = cursor.fetchall()
    monthly_data = {item['type']: item['total'] for item in monthly_summary}
    
    # Category-wise expenses
    cursor.execute('''
        SELECT category, SUM(amount) FROM transactions 
        WHERE type = 'expense' AND strftime('%m', date) = ? AND strftime('%Y', date) = ?
        GROUP BY category
    ''', (f'{current_month:02d}', str(current_year)))
    
    category_data = cursor.fetchall()
    
    # Recent transactions
    cursor.execute('''
        SELECT type, category, amount, description, date 
        FROM transactions 
        ORDER BY created_at DESC LIMIT 5
    ''')
    
    recent_transactions = cursor.fetchall()
    
    # Monthly trend data (last 6 months)
    trend_data = []
    for i in range(5, -1, -1):
        # A more accurate way to go back month by month
        target_date = (current_date.replace(day=1) - timedelta(days=i*28)).replace(day=1)
        month = target_date.month
        year = target_date.year
        
        cursor.execute('''
            SELECT type, SUM(amount) as total FROM transactions 
            WHERE strftime('%m', date) = ? AND strftime('%Y', date) = ?
            GROUP BY type
        ''', (f'{month:02d}', str(year)))
        
        month_summary = cursor.fetchall()
        month_data_dict = {item['type']: item['total'] for item in month_summary}
        trend_data.append({
            'month': target_date.strftime('%B'),
            'income': month_data_dict.get('income', 0),
            'expense': month_data_dict.get('expense', 0)
        })
    
    conn.close()
    
    return render_template('dashboard.html', 
                           monthly_data=monthly_data,
                           category_data=category_data,
                           recent_transactions=recent_transactions,
                           trend_data=json.dumps(trend_data))

@app.route('/add_transaction', methods=['GET', 'POST'])
def add_transaction():
    if request.method == 'POST':
        transaction_type = request.form['type']
        category = request.form['category']
        amount = float(request.form['amount'])
        description = request.form['description']
        date = request.form['date']
        
        conn = sqlite3.connect('finance_tracker.db')
        cursor = conn.cursor()
        
        cursor.execute('''
            INSERT INTO transactions (type, category, amount, description, date)
            VALUES (?, ?, ?, ?, ?)
        ''', (transaction_type, category, amount, description, date))
        
        conn.commit()
        conn.close()
        
        flash('Transaction added successfully!', 'success')
        return redirect(url_for('dashboard'))
    
    return render_template('add_transaction.html')

@app.route('/transactions')
def transactions():
    conn = sqlite3.connect('finance_tracker.db')
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT id, type, category, amount, description, date 
        FROM transactions 
        ORDER BY date DESC
    ''')
    
    all_transactions = cursor.fetchall()
    conn.close()
    
    return render_template('transactions.html', transactions=all_transactions)

# --- NEW DELETE ROUTE ---
@app.route('/delete_transaction/<int:transaction_id>', methods=['POST'])
def delete_transaction(transaction_id):
    conn = sqlite3.connect('finance_tracker.db')
    cursor = conn.cursor()
    
    cursor.execute('DELETE FROM transactions WHERE id = ?', (transaction_id,))
    
    conn.commit()
    conn.close()
    
    flash('Transaction deleted successfully!', 'success')
    return redirect(url_for('transactions'))

@app.route('/budget', methods=['GET', 'POST'])
def budget():
    conn = sqlite3.connect('finance_tracker.db')
    cursor = conn.cursor()
    current_date = datetime.now()

    if request.method == 'POST':
        category = request.form['category']
        amount = float(request.form['amount'])
        
        cursor.execute('''
            INSERT OR REPLACE INTO budgets (id, category, amount, month, year)
            VALUES ((SELECT id FROM budgets WHERE category = ? AND month = ? AND year = ?), ?, ?, ?, ?)
        ''', (category, current_date.month, current_date.year, category, amount, current_date.month, current_date.year))
        
        conn.commit()
        flash('Budget updated successfully!', 'success')
        conn.close()
        return redirect(url_for('budget'))

    # Get current budgets
    cursor.execute('''
        SELECT category, amount FROM budgets 
        WHERE month = ? AND year = ?
    ''', (current_date.month, current_date.year))
    
    budgets = dict(cursor.fetchall())
    
    # Get actual spending for budget categories
    budget_vs_actual = []
    
    # Also include categories with spending but no set budget
    cursor.execute('''
        SELECT DISTINCT category FROM transactions
        WHERE type = 'expense' AND strftime('%m', date) = ? AND strftime('%Y', date) = ?
    ''', (f'{current_date.month:02d}', str(current_date.year)))
    
    all_expense_categories = {row[0] for row in cursor.fetchall()}
    all_categories = set(budgets.keys()) | all_expense_categories

    for category in all_categories:
        budget_amount = budgets.get(category, 0)
        cursor.execute('''
            SELECT SUM(amount) FROM transactions 
            WHERE category = ? AND type = 'expense' 
            AND strftime('%m', date) = ? AND strftime('%Y', date) = ?
        ''', (category, f'{current_date.month:02d}', str(current_date.year)))
        
        actual_spending = cursor.fetchone()[0] or 0
        budget_vs_actual.append({
            'category': category,
            'budget': budget_amount,
            'actual': actual_spending,
            'percentage': (actual_spending / budget_amount * 100) if budget_amount > 0 else 0
        })
    
    conn.close()
    
    return render_template('budget.html', budget_vs_actual=budget_vs_actual)


@app.route('/api/chart_data')
def chart_data():
    conn = sqlite3.connect('finance_tracker.db')
    cursor = conn.cursor()
    
    current_date = datetime.now()
    current_month = current_date.month
    current_year = current_date.year
    
    # Category-wise expenses for pie chart
    cursor.execute('''
        SELECT category, SUM(amount) FROM transactions 
        WHERE type = 'expense' AND strftime('%m', date) = ? AND strftime('%Y', date) = ?
        GROUP BY category
    ''', (f'{current_month:02d}', str(current_year)))
    
    category_data = cursor.fetchall()
    
    conn.close()
    
    return jsonify({
        'categories': [item[0] for item in category_data],
        'amounts': [item[1] for item in category_data]
    })

if __name__ == '__main__':
   
    init_db()

 