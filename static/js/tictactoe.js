/*
 * MindCraft — Break-time Tic-Tac-Toe
 *
 * Isolated module: every identifier is prefixed ttt_ so there is
 * no risk of collision with timer.js or any other script.
 *
 * The game has NO effect on XP, levels, or the leaderboard.
 * Wins / losses / draws are tracked only for the current page session.
 *
 * Public interface used by timer.js:
 *   ttt_show()  — reveal the game panel and start a fresh game
 *   ttt_hide()  — hide the panel when the break ends
 */

// ─── Game state ───────────────────────────────────────────────────────────────
var tttState = {
    board:      Array(9).fill(null),   // null | 'X' | 'O'
    playerTurn: true,
    gameOver:   false,
    wins:       0,
    losses:     0,
    draws:      0,
};

// ─── Public interface ─────────────────────────────────────────────────────────

function ttt_show() {
    var panel = document.getElementById('breakGamePanel');
    if (panel) {
        panel.style.display = '';
        ttt_reset();
    }
}

function ttt_hide() {
    var panel = document.getElementById('breakGamePanel');
    if (panel) panel.style.display = 'none';
}

// ─── Game control ─────────────────────────────────────────────────────────────

function ttt_reset() {
    tttState.board      = Array(9).fill(null);
    tttState.playerTurn = true;
    tttState.gameOver   = false;
    ttt_render();
    ttt_setStatus('Your turn — you are X');
}

function ttt_playerMove(index) {
    if (tttState.gameOver)     return;
    if (!tttState.playerTurn)  return;
    if (tttState.board[index]) return;      // cell already occupied

    tttState.board[index] = 'X';
    tttState.playerTurn   = false;
    ttt_render();

    var result = ttt_checkWinner();
    if (result) { ttt_endGame(result); return; }

    ttt_setStatus("Computer's turn…");
    setTimeout(ttt_computerMove, 450);
}

function ttt_computerMove() {
    // Collect empty cells and pick one at random
    var empty = [];
    for (var i = 0; i < 9; i++) {
        if (!tttState.board[i]) empty.push(i);
    }
    if (!empty.length) return;

    var pick = empty[Math.floor(Math.random() * empty.length)];
    tttState.board[pick] = 'O';
    tttState.playerTurn  = true;
    ttt_render();

    var result = ttt_checkWinner();
    if (result) { ttt_endGame(result); return; }

    ttt_setStatus('Your turn — you are X');
}

// ─── Win detection ────────────────────────────────────────────────────────────

function ttt_checkWinner() {
    var lines = [
        [0, 1, 2], [3, 4, 5], [6, 7, 8],   // rows
        [0, 3, 6], [1, 4, 7], [2, 5, 8],   // columns
        [0, 4, 8], [2, 4, 6],               // diagonals
    ];

    for (var i = 0; i < lines.length; i++) {
        var a = lines[i][0], b = lines[i][1], c = lines[i][2];
        if (tttState.board[a] &&
            tttState.board[a] === tttState.board[b] &&
            tttState.board[a] === tttState.board[c]) {
            return tttState.board[a];        // 'X' or 'O'
        }
    }

    // All cells filled — draw
    if (tttState.board.every(function (v) { return v !== null; })) return 'draw';

    return null;   // game still in progress
}

function ttt_endGame(result) {
    tttState.gameOver = true;
    if (result === 'X') {
        tttState.wins++;
        ttt_setStatus('You win!');
    } else if (result === 'O') {
        tttState.losses++;
        ttt_setStatus('Computer wins.');
    } else {
        tttState.draws++;
        ttt_setStatus("It's a draw.");
    }
    ttt_renderScore();
}

// ─── Rendering ────────────────────────────────────────────────────────────────

function ttt_render() {
    for (var i = 0; i < 9; i++) {
        var cell = document.getElementById('ttt-cell-' + i);
        if (!cell) return;
        var val = tttState.board[i];
        cell.textContent = val || '';
        cell.className   = 'ttt-cell';
        if (val === 'X') cell.className += ' ttt-x';
        if (val === 'O') cell.className += ' ttt-o';
        if (val)         cell.className += ' ttt-taken';
    }
}

function ttt_setStatus(msg) {
    var el = document.getElementById('tttStatus');
    if (el) el.textContent = msg;
}

function ttt_renderScore() {
    var w = document.getElementById('tttWins');
    var l = document.getElementById('tttLosses');
    var d = document.getElementById('tttDraws');
    if (w) w.textContent = tttState.wins;
    if (l) l.textContent = tttState.losses;
    if (d) d.textContent = tttState.draws;
}
