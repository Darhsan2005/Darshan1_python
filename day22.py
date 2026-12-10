# python basic practice questions

# name=input("Enter your name:") 
# age=input("Enter your age:")
# print(f"Hello {name}, you are {age} years old.") 

# num=int(input("Enter a number:"))
# if num>0:
#     print("The number is positive.")
# elif num<0:
#     print("The number is negative.")
# else:
#     print("The number is zero.")

# num=int(input("enter the number:")) 
# if num%2==0: 
#  print("EVEN") 
# else: 
#    print("ODD")

# num1=int(input("Enter first number:"))
# num2=int(input("Enter second number:")) 
# num3=int(input("Enter third number:"))
# if num1>=num2 and num1>=num3:
#     print(f"largest number is {num1}")
# elif num2>=num1 and num2>=num3:
#     print(f"largest number is {num2}")
# else:
#    print(f"largest number is {num3}")

# num=int(input("enter a number:")) 
# for i in range(1,11): 
#  print(f"{num} x {i} = {num*i}")

# total=0 
# for i in range(1,11): 
#     total+=i
# print(f"sum of first 10 numbers is {total}")

# count=0 
# for i in range(1,21): 
#     if i%2==0:
#      count+=1 
# print(count)

num=int(input("enter a number:")) 
fact=1 
for i in range(1,num+1): 
    fact*=i 
print(f"factorial of {num} is {fact}")