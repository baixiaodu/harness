import { Injectable, UnauthorizedException, ConflictException } from '@nestjs/common';
import { PrismaService } from '../../prisma.service';
import { JwtService } from './jwt.service';
import * as bcrypt from 'bcryptjs';

export interface LoginDto {
  email: string;
  password: string;
}

export interface RegisterDto {
  email: string;
  password: string;
  name?: string;
}

@Injectable()
export class AuthService {
  constructor(
    private prismaService: PrismaService,
    private jwtService: JwtService,
  ) {}

  /**
   * Login with email and password, return JWT token
   */
  async login(email: string, password: string): Promise<{ accessToken: string }> {
    const user = await this.prismaService.user.findUnique({ where: { email } });

    if (!user) {
      throw new UnauthorizedException('Invalid credentials');
    }

    const isPasswordValid = await bcrypt.compare(password, user.password);

    if (!isPasswordValid) {
      throw new UnauthorizedException('Invalid credentials');
    }

    const accessToken = this.jwtService.sign({
      sub: user.id,
      email: user.email,
      roleId: user.roleId,
    });

    return { accessToken };
  }

  /**
   * Register a new user
   */
  async register(email: string, password: string, name?: string): Promise<{ accessToken: string }> {
    const existingUser = await this.prismaService.user.findUnique({ where: { email } });

    if (existingUser) {
      throw new ConflictException('User already exists');
    }

    const hashedPassword = await bcrypt.hash(password, 10);

    const user = await this.prismaService.user.create({
      data: {
        email,
        password: hashedPassword,
        name,
        roleId: 1, // Default to first role (should be configured)
      },
    });

    const accessToken = this.jwtService.sign({
      sub: user.id,
      email: user.email,
      roleId: user.roleId,
    });

    return { accessToken };
  }

  /**
   * Validate user by ID
   */
  async validateUser(id: number): Promise<{ id: number; email: string; name: string | null; roleId: number }> {
    const user = await this.prismaService.user.findUnique({
      where: { id },
      select: {
        id: true,
        email: true,
        name: true,
        roleId: true,
      },
    });

    if (!user) {
      throw new UnauthorizedException('User not found');
    }

    return user;
  }
}
