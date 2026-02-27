def base7_to_decimal(s):
    return int(s, 7)

def decimal_to_base7(n):
    if n == 0:
        return '0'
    digits = []
    while n > 0:
        digits.append(str(n % 7))
        n = n // 7
    return ''.join(reversed(digits))

def main():
    try:
        num1 = input("Enter the first base-7 number: ")
        num2 = input("Enter the second base-7 number: ")
        decimal1 = base7_to_decimal(num1)
        decimal2 = base7_to_decimal(num2)
        total = decimal1 + decimal2
        result = decimal_to_base7(total)
        print(f"The sum in base-7 is: {result}")
    except ValueError as e:
        print(f"Invalid input: {e}")

if __name__ == "__main__":
    main()