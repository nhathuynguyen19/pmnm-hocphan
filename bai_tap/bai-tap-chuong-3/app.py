import os
import secrets
import sqlite3

import click
from flask import Flask, abort, flash, jsonify, redirect, render_template, request, session, url_for
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase

from data import BOOKS


class Base(DeclarativeBase):
    pass


db = SQLAlchemy(model_class=Base)


@event.listens_for(Engine, 'connect')
def enable_foreign_keys(connection, record):
    if isinstance(connection, sqlite3.Connection):
        connection.execute('PRAGMA foreign_keys=ON')


class Category(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, unique=True)
    # Để SQLite tự cưỡng chế RESTRICT, không tự đổi khóa ngoại sách thành NULL.
    books = db.relationship('Book', back_populates='category', passive_deletes='all')


class Book(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    author = db.Column(db.String(100), nullable=False)
    year = db.Column(db.Integer, db.CheckConstraint('year BETWEEN 1 AND 9999'), nullable=False)
    available = db.Column(db.Boolean, nullable=False, default=True)
    category_id = db.Column(db.Integer, db.ForeignKey('category.id', ondelete='RESTRICT'), nullable=False, index=True)
    category = db.relationship('Category', back_populates='books')

    def to_dict(self):
        return dict(id=self.id, title=self.title, author=self.author, year=self.year,
                    category=self.category.name, available=self.available)


def create_app(config=None):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ.get('SECRET_KEY') or secrets.token_hex(32),
        SQLALCHEMY_DATABASE_URI='sqlite:///library.db',
    )
    if config:
        app.config.update(config)
    db.init_app(app)
    with app.app_context():
        db.create_all()

    # Token bảo vệ form POST; không cần thêm thư viện form riêng.
    @app.before_request
    def protect_forms():
        if 'csrf_token' not in session:
            session['csrf_token'] = secrets.token_hex(32)
        if request.method == 'POST':
            token = request.form.get('csrf_token', '')
            if not secrets.compare_digest(token.encode(), session['csrf_token'].encode()):
                abort(400, description='Form đã hết hạn. Hãy tải lại trang rồi thử lại.')

    @app.route('/')
    def index():
        categories = db.session.scalars(db.select(Category).order_by(Category.name)).all()
        total = db.session.scalar(db.select(db.func.count(Book.id)))
        available = db.session.scalar(db.select(db.func.count(Book.id)).where(Book.available.is_(True)))
        return render_template('index.html', categories=categories, total=total, available=available)

    @app.route('/categories')
    def categories_list():
        categories = db.session.scalars(db.select(Category).order_by(Category.name)).all()
        return render_template('categories.html', categories=categories)

    @app.route('/categories/new', methods=['GET', 'POST'])
    @app.route('/categories/<int:category_id>/edit', methods=['GET', 'POST'])
    def category_form(category_id=None):
        category = db.get_or_404(Category, category_id) if category_id is not None else None
        name = category.name if category else ''
        error = None
        if request.method == 'POST':
            name = request.form.get('name', '').strip()
            if not name or len(name) > 100:
                error = 'Tên danh mục phải từ 1 đến 100 ký tự.'
            else:
                duplicate = db.session.scalar(db.select(Category).where(Category.name == name))
                if duplicate and (category is None or duplicate.id != category.id):
                    error = 'Tên danh mục đã tồn tại.'
            if not error:
                if category is None:
                    category = Category()
                    db.session.add(category)
                category.name = name
                try:
                    db.session.commit()
                except IntegrityError:
                    db.session.rollback()
                    error = 'Tên danh mục đã tồn tại.'
                else:
                    flash('Đã lưu danh mục.')
                    return redirect(url_for('categories_list'))
        return render_template('category_form.html', category=category, name=name, error=error), 400 if error else 200

    @app.route('/categories/<int:category_id>/delete', methods=['POST'])
    def category_delete(category_id):
        category = db.get_or_404(Category, category_id)
        if category.books:
            abort(409, description='Danh mục đang có sách. Hãy chuyển hoặc xóa sách trước khi xóa danh mục.')
        db.session.delete(category)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            abort(409, description='Danh mục vừa có sách được thêm vào. Hãy tải lại trang.')
        flash('Đã xóa danh mục.')
        return redirect(url_for('categories_list'))

    @app.route('/books')
    def books_list():
        raw_category = request.args.get('category', '')
        query = db.select(Book).order_by(Book.id)
        category_filter = None
        if raw_category:
            try:
                category_filter = int(raw_category)
            except ValueError:
                abort(400, description='Mã danh mục không hợp lệ.')
            db.get_or_404(Category, category_filter)
            query = query.where(Book.category_id == category_filter)
        return render_template('books.html', books=db.session.scalars(query).all(),
                               categories=db.session.scalars(db.select(Category).order_by(Category.name)).all(),
                               category_filter=category_filter)

    @app.route('/books/<int:book_id>')
    def book_detail(book_id):
        return render_template('book_detail.html', book=db.get_or_404(Book, book_id))

    @app.route('/books/new', methods=['GET', 'POST'])
    @app.route('/books/<int:book_id>/edit', methods=['GET', 'POST'])
    def book_form(book_id=None):
        book = db.get_or_404(Book, book_id) if book_id is not None else None
        categories = db.session.scalars(db.select(Category).order_by(Category.name)).all()
        values = dict(title=book.title, author=book.author, year=book.year,
                      category_id=str(book.category_id), available=book.available) if book else dict(
                          title='', author='', year='', category_id='', available=True)
        errors = []
        if request.method == 'POST':
            values = {key: request.form.get(key, '').strip() for key in ('title', 'author', 'year', 'category_id')}
            values['available'] = request.form.get('available') == 'on'
            if not values['title'] or len(values['title']) > 200:
                errors.append('Tên sách phải từ 1 đến 200 ký tự.')
            if not values['author'] or len(values['author']) > 100:
                errors.append('Tác giả phải từ 1 đến 100 ký tự.')
            try:
                year = int(values['year'])
                if not 1 <= year <= 9999:
                    raise ValueError
            except ValueError:
                errors.append('Năm xuất bản phải là số nguyên từ 1 đến 9999.')
            try:
                category_id = int(values['category_id'])
                if db.session.get(Category, category_id) is None:
                    raise ValueError
            except ValueError:
                errors.append('Hãy chọn một danh mục đang tồn tại.')
            if not errors:
                if book is None:
                    book = Book()
                    db.session.add(book)
                book.title = values['title']
                book.author = values['author']
                book.year = year
                book.category_id = category_id
                book.available = values['available']
                try:
                    db.session.commit()
                except IntegrityError:
                    db.session.rollback()
                    abort(409, description='Dữ liệu danh mục đã thay đổi. Hãy tải lại trang rồi thử lại.')
                flash('Đã lưu sách.')
                return redirect(url_for('books_list'))
        return render_template('book_form.html', book=book, values=values, categories=categories,
                               errors=errors), 400 if errors else 200

    @app.route('/books/<int:book_id>/delete', methods=['POST'])
    def book_delete(book_id):
        book = db.get_or_404(Book, book_id)
        db.session.delete(book)
        db.session.commit()
        flash('Đã xóa sách.')
        return redirect(url_for('books_list'))

    # Giữ hai API đọc của bài tập cũ, nhưng đọc dữ liệu từ SQLite.
    @app.route('/api/books')
    def api_books():
        return jsonify([book.to_dict() for book in db.session.scalars(db.select(Book).order_by(Book.id))])

    @app.route('/api/books/<int:book_id>')
    def api_book_detail(book_id):
        book = db.session.get(Book, book_id)
        if book is None:
            return jsonify(error=f'Không có sách với ID = {book_id}'), 404
        return jsonify(book.to_dict())

    @app.errorhandler(400)
    @app.errorhandler(404)
    @app.errorhandler(409)
    def error_page(error):
        return render_template('error.html', error=error), error.code

    @app.cli.command('seed')
    def seed():
        """Nạp 5 sách mẫu, chỉ khi cả hai bảng đang rỗng."""
        if db.session.scalar(db.select(Category.id).limit(1)) is not None or db.session.scalar(db.select(Book.id).limit(1)) is not None:
            click.echo('Đã có dữ liệu; không nạp thêm mẫu.')
            return
        categories = {}
        for item in BOOKS:
            name = item['category']
            if name not in categories:
                categories[name] = Category(name=name)
                db.session.add(categories[name])
            db.session.add(Book(title=item['title'], author=item['author'], year=item['year'],
                                available=item['available'], category=categories[name]))
        db.session.commit()
        click.echo('Đã nạp 4 danh mục và 5 sách mẫu.')

    return app


app = create_app()

if __name__ == '__main__':
    app.run(debug=True)
