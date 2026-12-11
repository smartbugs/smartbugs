pragma solidity 0.4.26;
// edge case: syntax error (missing semicolon) -> solc fails
contract CompileError {
    uint x
    function f() public { x = 1; }
}
