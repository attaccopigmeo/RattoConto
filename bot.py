import os
import asyncio
import logging
import sqlalchemy
from sqlalchemy.ext.asyncio import create_async_engine
from tabulate import tabulate
from datetime import date
import matplotlib.pyplot as plt
import io

import matplotlib
matplotlib.use('Agg')

from aiogram import Bot, Dispatcher, types
from aiogram.filters.command import Command, CommandObject

BOT_TOKEN = os.getenv("BOT_TOKEN")
DB_HOST = os.getenv("DB_HOST")
DB_PORT = os.getenv("DB_PORT")
DB_NAME = os.getenv("POSTGRES_DB")
DB_USER = os.getenv("POSTGRES_USER")
DB_PASSWORD = os.getenv("POSTGRES_PASSWORD")

logging.basicConfig(level=logging.INFO)

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

engine = create_async_engine(f'postgresql+asyncpg://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}')
metadata = sqlalchemy.MetaData()

expends = sqlalchemy.Table(
    'expends', metadata,
    sqlalchemy.Column('id', sqlalchemy.Integer, primary_key=True),
    sqlalchemy.Column('user_id', sqlalchemy.BigInteger),
    sqlalchemy.Column('category', sqlalchemy.String(30)),
    sqlalchemy.Column('amount', sqlalchemy.DECIMAL(9,2)),
    sqlalchemy.Column('date', sqlalchemy.Date),
    sqlalchemy.Column('comment', sqlalchemy.String(200)),
)

@dp.message(Command('add'))
async def cmd_add(message: types.Message, command: CommandObject):
    if command.args is None:
        await message.answer('Ошибка! Необходимо предоставить данные o расходах в формате <code>сумма категория описание</code>.')
        return
    try:
        category, amount, descr = command.args.split(' ', maxsplit=2)
        async with engine.connect() as conn:
            await conn.execute(expends.insert().values(
                user_id=message.from_user.id,
                category=category,
                amount=amount,
                date=date.today(),
                comment=descr
            ))
            await conn.commit()
    except ValueError:
        await message.answer('Ошибка! Необходимо предоставить данные o расходах в формате <code>сумма категория описание</code>.')
        return


@dp.message(Command('today'))
async def cmd_today(message: types.Message):
    async with engine.connect() as conn:
        result = await conn.execute(expends.select() \
                            .where(expends.c.user_id == message.from_user.id) \
                            .where(expends.c.date == date.today()))
    data = []
    for row in result:
        data.append({'Категория': row[2], 'Сумма': row[3], 'Комментарий': row[5]})
    if len(data) == 0:
        await message.answer('Расходов за сегодня нет!')
    else:
        await message.answer(tabulate(data, headers='keys'))


@dp.message(Command('month'))
async def cmd_month(message: types.Message, command: CommandObject):
    if command.args is None:
        await message.answer('Ошибка! Необходимо предоставить месяц и год для вывода в формате <code>год номер_месяца</code>.')
        return
    try:
        year, month = map(int, command.args.split(' ', maxsplit=1))
    except ValueError:
        await message.answer('Ошибка! Необходимо предоставить месяц и год для вывода в формате <code>год номер_месяца</code>.')
        return
    async with engine.connect() as conn:
        result = await conn.execute(expends.select() \
                                .where(expends.c.user_id == message.from_user.id) \
                                .where(sqlalchemy.extract('year', expends.c.date) == year) \
                                .where(sqlalchemy.extract('month', expends.c.date) == month))
    data = []
    for row in result:
        data.append({'Категория': row[2], 'Сумма': row[3], 'Комментарий': row[5]})
    if len(data) == 0:
        await message.answer('Расходов за месяц нет!')
    else:
        await message.answer(tabulate(data, headers='keys'))


@dp.message(Command('stats'))
async def cmd_stats(message: types.Message, command: CommandObject):
    year, month, day = date.today().year, date.today().month, date.today().day
    if command.args is not None:
        try:
            tokens = command.args.split(' ')
            if len(tokens) > 3:
                raise ValueError()
            year = int(tokens[0])
            if len(tokens) >= 2:
                month = int(tokens[1])
            else:
                month = None
            if len(tokens) == 3:
                day = int(tokens[2])
            else:
                day = None
        except ValueError:
            await message.answer('Ошибка! Необходимо предоставить не более трёх чисел в формате: <code>год [месяц] [день]</code>.')
            return
    # SELECT category, SUM(amount) FROM expends WHERE user_id = ... GROUP BY category
    query = sqlalchemy.select(expends.c.category, sqlalchemy.func.sum(expends.c.amount)) \
                   .where(expends.c.user_id == message.from_user.id) \
                   .where(sqlalchemy.extract('year', expends.c.date) == year)
    if month is not None:
        query = query.where(sqlalchemy.extract('month', expends.c.date) == month)
    if day is not None:
        query = query.where(sqlalchemy.extract('day', expends.c.date) == day)
    async with engine.connect() as conn:
        result = await conn.execute(query.group_by(expends.c.category))
    data = []
    categories = []
    amounts = []
    for row in result:
        data.append({'Категория': row[0], 'Сумма': row[1]})
        categories.append(row[0])
        amounts.append(row[1])
    if len(data) == 0:
        await message.answer('Расходов нет!')
    else:
        await message.answer(tabulate(data, headers='keys'))
        
        plt.figure()
        plt.pie(amounts, labels=categories, autopct='%1.1f')
        plt.title('Расходы')
        
        buffer = io.BytesIO()
        plt.savefig(buffer, format='png')
        buffer.seek(0)
        plt.close()
        
        chart = types.BufferedInputFile(buffer.read(), filename='plot.png')
        await message.answer_photo(chart)


async def main():
    async with engine.begin() as conn:
        await conn.run_sync(metadata.create_all)
    
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == '__main__':
    asyncio.run(main())